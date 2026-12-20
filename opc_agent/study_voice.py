"""Short in-memory speech turns for the First100 participant service."""

import os
import queue
import subprocess
import tempfile
import threading
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException, Response
from fastapi.responses import StreamingResponse

_decoder_lock = threading.Lock()
_speakers = threading.BoundedSemaphore(3)
_qwen_speakers = threading.BoundedSemaphore(3)
MAX_PCM = 32 * 16000 * 2


@lru_cache(maxsize=1)
def decoder():
    from faster_whisper import WhisperModel
    from opencc import OpenCC

    return WhisperModel(
        os.environ.get("STUDY_WHISPER", "base"),
        device="cpu",
        compute_type="int8",
        cpu_threads=4,
        local_files_only=True,
    ), OpenCC("t2s")


def recognize(pcm: bytes):
    if len(pcm) > MAX_PCM or len(pcm) % 2 or len(pcm) < 6400:
        raise HTTPException(422, "请重新说一遍，单次控制在 30 秒以内。")
    try:
        import numpy as np

        signal = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        if np.max(np.abs(signal)) < 0.008:
            return {"text": ""}
        with _decoder_lock:
            model, converter = decoder()
            parts, _ = model.transcribe(
                signal,
                language="zh",
                beam_size=1,
                condition_on_previous_text=False,
                temperature=0,
                no_speech_threshold=0.55,
            )
            text = "".join(part.text for part in parts if part.avg_logprob > -1.1)
            return {"text": converter.convert(text.strip())[:1000]}
    except Exception as exc:
        raise HTTPException(503, "语音识别暂不可用，请改用文字回答。") from exc


def speak(text):
    # Pass the phrase over stdin. Do not interpret user-supplied speech commands.
    text = text.translate(str.maketrans("", "", "[]\x00"))
    try:
        with _speakers, tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "question.wav"
            subprocess.run(
                [
                    "/usr/bin/say",
                    "-v",
                    "Tingting",
                    "-r",
                    "198",
                    "-o",
                    str(path),
                    "--data-format=LEI16@22050",
                ],
                input=text.encode(),
                check=True,
                timeout=8,
                capture_output=True,
            )
            return Response(path.read_bytes(), media_type="audio/wav")
    except (OSError, subprocess.SubprocessError) as exc:
        raise HTTPException(503, "系统朗读暂不可用") from exc


def speak_qwen(text):
    """Stream MP3 frames from DashScope. Only this server sees the API key."""
    key = os.getenv("DASHSCOPE_API_KEY")
    if not key:
        raise HTTPException(503, "尚未配置百炼语音密钥")
    if not _qwen_speakers.acquire(blocking=False):
        raise HTTPException(429, "语音服务繁忙，请稍后重试")

    from dashscope.audio.tts_v2 import AudioFormat, ResultCallback, SpeechSynthesizer
    import dashscope

    frames = queue.Queue(maxsize=128)
    end = object()
    dashscope.api_key = key

    class AudioCallback(ResultCallback):
        def on_data(self, data):
            frames.put(data)

        def on_error(self, message):
            frames.put(RuntimeError(str(message)))

    def generate():
        try:
            player = SpeechSynthesizer(
                model=os.getenv("STUDY_TTS_MODEL", "qwen-audio-3.1-tts-flash"),
                voice=os.getenv("STUDY_TTS_VOICE", "longanhuan_v3.1"),
                format=AudioFormat.MP3_24000HZ_MONO_256KBPS,
                instruction="像温和、好奇的中文研究员一样自然地说话，语速稍慢，有适当停顿。",
                callback=AudioCallback(),
                workspace=os.getenv("DASHSCOPE_WORKSPACE_ID") or None,
                url=os.getenv("DASHSCOPE_WS_URL") or None,
            )
            player.streaming_call(text)
            player.streaming_complete(30000)
        except Exception as exc:
            frames.put(exc)
        finally:
            frames.put(end)

    threading.Thread(target=generate, daemon=True).start()

    def chunks():
        try:
            while True:
                item = frames.get(timeout=35)
                if item is end:
                    break
                if isinstance(item, Exception):
                    raise item
                yield item
        finally:
            _qwen_speakers.release()

    return StreamingResponse(
        chunks(), media_type="audio/mpeg", headers={"Cache-Control": "no-store"}
    )
