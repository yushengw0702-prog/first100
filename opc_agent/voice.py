"""女声语音合成（豆包优先，未配置时回退 Edge 神经网络 TTS）。

供网页 Agent 在语音访谈模式下开口向体验者提问使用：
前端把助手回复文本发到 /api/voice/tts，本模块合成 MP3 并缓存到
runs/media/voice/，前端直接播放。

提供方（VOICE_TTS_PROVIDER，默认 auto）：
- doubao：火山引擎豆包语音大模型。音色不是下载到本地的文件，而是云端
  voice_type，通过官方 TTS 接口合成；需要火山引擎账号的 AppID 与
  Access Token（在火山引擎控制台「语音合成」创建应用后获取），
  填入 .env 的 VOLC_TTS_APP_ID / VOLC_TTS_ACCESS_TOKEN。
- edge：微软 Edge 神经网络女声（edge-tts），无需 Key，需要联网合成。
auto 时：已配豆包凭据用豆包，否则用 Edge；两者都不可用时由前端回退浏览器语音。

设计要点：
- 文本先清洗（去 Markdown/链接/代码块）再按句分段合成，长文本自动切片拼接；
- 相同文本+音色+语速按哈希缓存，重复提问直接命中、不重复合成；
- 任何提供方缺失都只影响朗读，不影响原有聊天/工具流程。

环境变量（.env）：
    VOICE_TTS_ENABLED          是否启用后端合成，默认 true
    VOICE_TTS_PROVIDER         auto（默认）/ doubao / edge
    VOICE_TTS_DEFAULT_VOICE    默认音色 key（按提供方各有默认值）
    VOICE_TTS_RATE             默认语速，如 +5% / -10%，默认 +5%
    VOICE_TTS_PITCH            默认音调（仅 Edge 生效），默认 +0Hz
    VOLC_TTS_APP_ID            豆包/火山引擎应用 AppID（或 OPENSPEECH_APPID）
    VOLC_TTS_ACCESS_TOKEN      豆包/火山引擎 Access Token（或 OPENSPEECH_TOKEN）
    VOLC_TTS_CLUSTER           服务集群，默认 volcano_tts
    VOLC_TTS_UID               调用方标识，默认 opc-agent
    VOLC_TTS_EMOTION           可选情绪，如 happy；留空不启用
    VOLC_TTS_SPEAKER           自定义 voice_type（配合音色 key=custom 使用）
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import re
import shutil
import uuid
from pathlib import Path

# Edge 女声（未配置豆包时使用）
VOICES: dict[str, dict[str, str]] = {
    "xiaoxiao": {"label": "晓晓 · 温暖女声（默认）", "voice_id": "zh-CN-XiaoxiaoNeural", "locale": "zh-CN"},
    "xiaohan": {"label": "晓涵 · 情感女声", "voice_id": "zh-CN-XiaohanNeural", "locale": "zh-CN"},
    "xiaoyi": {"label": "晓伊 · 年轻女声", "voice_id": "zh-CN-XiaoyiNeural", "locale": "zh-CN"},
    "xiaoyou": {"label": "晓悠 · 活泼女声", "voice_id": "zh-CN-XiaoyouNeural", "locale": "zh-CN"},
    "xiaomeng": {"label": "晓梦 · 女声", "voice_id": "zh-CN-XiaomengNeural", "locale": "zh-CN"},
    "xiaomo": {"label": "晓墨 · 女声", "voice_id": "zh-CN-XiaomoNeural", "locale": "zh-CN"},
    "xiaoxuan": {"label": "晓萱 · 女声", "voice_id": "zh-CN-XiaoxuanNeural", "locale": "zh-CN"},
    "hiu-gaai": {"label": "曉佳 · 粤语女声", "voice_id": "zh-HK-HiuGaaiNeural", "locale": "zh-HK"},
    "hiu-mimi": {"label": "曉彌 · 粤语年轻女声", "voice_id": "zh-HK-HiuMimiNeural", "locale": "zh-HK"},
    "hsiao-yu": {"label": "曉玉 · 台灣女聲", "voice_id": "zh-TW-HsiaoYuNeural", "locale": "zh-TW"},
}

DEFAULT_VOICE_KEY = "xiaoxiao"

# 豆包（火山引擎）女声，均来自官方文档/SDK 示例确认的 voice_type；
# 账号开通的音色以火山引擎控制台为准，custom 可填任意 voice_type。
DOUBAO_VOICES: dict[str, dict[str, str]] = {
    "vv": {"label": "豆包 · ViVi 女声（默认）", "voice_id": "zh_female_vv_jupiter_bigtts", "locale": "zh-CN"},
    "wanqudashu": {"label": "豆包 · 女声（官方默认）", "voice_id": "zh_female_wanqudashu_moon_bigtts", "locale": "zh-CN"},
    "wenrouxiaoya": {"label": "豆包 · 温柔小雅", "voice_id": "zh_female_wenrouxiaoya_mars_bigtts", "locale": "zh-CN"},
    "tianmeixiaoyu": {"label": "豆包 · 甜美小玉", "voice_id": "zh_female_tianmeixiaoyu_mars_bigtts", "locale": "zh-CN"},
    "custom": {"label": "豆包 · 自定义音色（VOLC_TTS_SPEAKER）", "voice_id": "", "locale": "zh-CN"},
}

DOUBAO_DEFAULT_VOICE_KEY = "vv"
DOUBAO_HTTP_URL = "https://openspeech.bytedance.com/api/v1/tts"
MAX_TEXT_CHARS = 4000
SEGMENT_MAX_CHARS = 220


class VoiceUnavailableError(RuntimeError):
    """语音合成不可用（未配置凭据 / 未安装依赖 / 服务不可达）。"""


class VoiceValidationError(ValueError):
    """音色/语速/音调参数不合法。"""


def is_enabled() -> bool:
    return os.getenv("VOICE_TTS_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}


def edge_tts_available() -> bool:
    try:
        import edge_tts  # noqa: F401
    except Exception:
        return False
    return True


def doubao_credentials() -> tuple[str, str]:
    appid = os.getenv("VOLC_TTS_APP_ID", "").strip() or os.getenv("OPENSPEECH_APPID", "").strip()
    token = (
        os.getenv("VOLC_TTS_ACCESS_TOKEN", "").strip()
        or os.getenv("VOLC_TTS_TOKEN", "").strip()
        or os.getenv("OPENSPEECH_TOKEN", "").strip()
    )
    return appid, token


def doubao_configured() -> bool:
    appid, token = doubao_credentials()
    return bool(appid and token)


def active_provider() -> str:
    requested = os.getenv("VOICE_TTS_PROVIDER", "").strip().lower()
    if requested in {"doubao", "edge"}:
        return requested
    return "doubao" if doubao_configured() else "edge"


def provider_available() -> bool:
    if active_provider() == "doubao":
        return doubao_configured()
    return edge_tts_available()


def _active_voices() -> dict[str, dict[str, str]]:
    return DOUBAO_VOICES if active_provider() == "doubao" else VOICES


def list_voices() -> list[dict[str, str]]:
    provider = active_provider()
    return [
        {"key": key, "label": info["label"], "locale": info["locale"], "provider": provider}
        for key, info in _active_voices().items()
    ]


def default_voice_key() -> str:
    fallback = DOUBAO_DEFAULT_VOICE_KEY if active_provider() == "doubao" else DEFAULT_VOICE_KEY
    requested = os.getenv("VOICE_TTS_DEFAULT_VOICE", "").strip()
    if requested and requested in _active_voices():
        return requested
    return fallback


def _speaker_id_for(voice_key: str) -> str:
    if voice_key == "custom" and active_provider() == "doubao":
        custom = os.getenv("VOLC_TTS_SPEAKER", "").strip()
        if custom:
            return custom
        return DOUBAO_VOICES[DOUBAO_DEFAULT_VOICE_KEY]["voice_id"]
    for group in (VOICES, DOUBAO_VOICES):
        if voice_key in group:
            return group[voice_key]["voice_id"]
    raise VoiceValidationError(f"不支持的音色：{voice_key}")


def resolve_voice_key(requested: str | None) -> str:
    active = _active_voices()
    provider = active_provider()
    key = (requested or "").strip() or default_voice_key()
    if key in active:
        return key
    other_name = "edge" if provider == "doubao" else "doubao"
    other = DOUBAO_VOICES if provider == "edge" else VOICES
    if key in other:
        raise VoiceValidationError(
            f"音色 {key} 属于 {other_name} 提供方，与当前提供方 {provider} 不匹配；"
            "请更换音色，或调整 VOICE_TTS_PROVIDER / 豆包凭据配置。"
        )
    raise VoiceValidationError(f"不支持的音色：{key}。可选音色：{', '.join(active)}")


def normalize_rate(raw: str | None) -> str:
    value = (raw or "").strip() or os.getenv("VOICE_TTS_RATE", "").strip() or "+5%"
    match = re.fullmatch(r"([+-]?\d+)%", value)
    if not match:
        raise VoiceValidationError(f"语速格式不合法：{value}，应如 +5% 或 -10%。")
    percent = max(-50, min(50, int(match.group(1))))
    return f"{percent:+d}%"


def normalize_pitch(raw: str | None) -> str:
    value = (raw or "").strip() or os.getenv("VOICE_TTS_PITCH", "").strip() or "+0Hz"
    match = re.fullmatch(r"([+-]?\d+)Hz", value)
    if not match:
        raise VoiceValidationError(f"音调格式不合法：{value}，应如 +0Hz 或 -2Hz。")
    hz = max(-20, min(20, int(match.group(1))))
    return f"{hz:+d}Hz"


def rate_to_speed_ratio(rate: str) -> float:
    match = re.fullmatch(r"([+-]?\d+)%", rate or "+0%")
    percent = int(match.group(1)) if match else 0
    return max(0.5, min(2.0, 1.0 + percent / 100.0))


_CODE_BLOCK = re.compile(r"```.*?```", re.DOTALL)
_MD_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_BARE_URL = re.compile(r"<https?://[^>\s]+>|https?://[^\s<>\]]+|/(?:media|published)/[^\s<>\]]+")
_INLINE_CODE = re.compile(r"`([^`]*)`")
_PREFIX_CHARS = re.compile(r"^[\s>\-*+•#]+", re.MULTILINE)


def clean_text_for_speech(text: str) -> str:
    """把智能体的 Markdown 回复清洗成适合朗读的口语文本。

    代码块整段去掉（朗读代码没有意义）；链接保留显示文字；裸链接删除；
    标题/列表/引用符号去掉；表格竖线转停顿。不改变可见的对话正文。
    """
    cleaned = _CODE_BLOCK.sub(" ", str(text or ""))
    cleaned = _MD_LINK.sub(r"\1", cleaned)
    cleaned = _BARE_URL.sub(" ", cleaned)
    cleaned = _INLINE_CODE.sub(r"\1", cleaned)
    cleaned = _PREFIX_CHARS.sub("", cleaned)
    cleaned = cleaned.replace("**", "").replace("__", "").replace("|", "，")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


def split_text(text: str, max_chars: int = SEGMENT_MAX_CHARS) -> list[str]:
    """按句切分并打包到每段不超过 max_chars，超长单句在停顿点硬切。"""
    cleaned = clean_text_for_speech(text)
    if not cleaned:
        return []
    sentences = re.findall(r"[^。！？；.!?;]+[。！？；.!?;]?|[^。！？；.!?;]+$", cleaned)
    segments: list[str] = []
    current = ""
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        while len(sentence) > max_chars:
            if current:
                segments.append(current)
                current = ""
            cut = max(
                sentence.rfind("，", 0, max_chars),
                sentence.rfind("、", 0, max_chars),
                sentence.rfind(",", 0, max_chars),
                sentence.rfind(" ", 0, max_chars),
            )
            if cut <= 0:
                cut = max_chars
            segments.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if current and len(current) + len(sentence) > max_chars:
            segments.append(current)
            current = sentence
        else:
            current = f"{current}{sentence}" if current else sentence
    if current:
        segments.append(current)
    return [seg for seg in segments if seg.strip()]


def cache_key(text: str, voice_key: str, rate: str, pitch: str) -> str:
    payload = json.dumps(
        {
            "provider": active_provider(),
            "text": text,
            "speaker": _speaker_id_for(voice_key),
            "rate": rate,
            "pitch": pitch if active_provider() == "edge" else "",
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


async def _concat_segment_files(parts: list[Path], destination: Path, tmp_dir: Path) -> None:
    with destination.open("wb") as out:
        for part in parts:
            out.write(part.read_bytes())


async def _synthesize_edge_segments(segments: list[str], voice_id: str, rate: str, pitch: str, destination: Path) -> None:
    import edge_tts

    if len(segments) == 1:
        await edge_tts.Communicate(
            segments[0], voice_id, rate=rate, pitch=pitch,
            connect_timeout=8, receive_timeout=25, max_retries=0,
        ).save(str(destination))
        return
    tmp_dir = destination.parent / f".tmp-{destination.stem}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        parts: list[Path] = []
        for index, segment in enumerate(segments):
            part = tmp_dir / f"part-{index:03d}.mp3"
            await edge_tts.Communicate(
                segment, voice_id, rate=rate, pitch=pitch,
                connect_timeout=8, receive_timeout=25, max_retries=0,
            ).save(str(part))
            parts.append(part)
        await _concat_segment_files(parts, destination, tmp_dir)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _doubao_post_json(payload: dict[str, object], token: str) -> dict[str, object]:
    """同步调用豆包 TTS HTTP 接口（测试时可整体替换本函数，不走网络）。"""
    import httpx

    try:
        response = httpx.post(
            DOUBAO_HTTP_URL,
            json=payload,
            headers={"Authorization": f"Bearer;{token}", "Content-Type": "application/json"},
            timeout=60,
        )
    except Exception as exc:
        raise VoiceUnavailableError(f"豆包语音合成请求失败：{type(exc).__name__}（请检查网络与凭据配置）。") from exc
    if response.status_code != 200:
        raise VoiceUnavailableError(f"豆包语音合成失败（HTTP {response.status_code}），请检查 AppID/Token 与音色开通状态。")
    try:
        data = response.json()
    except Exception as exc:
        raise VoiceUnavailableError("豆包语音合成返回了无法解析的响应。") from exc
    if not isinstance(data, dict):
        raise VoiceUnavailableError("豆包语音合成返回了无法解析的响应。")
    return data


async def _synthesize_doubao_segments(segments: list[str], speaker_id: str, rate: str, pitch: str, destination: Path) -> None:
    appid, token = doubao_credentials()
    if not appid or not token:
        raise VoiceUnavailableError("未配置豆包凭据（VOLC_TTS_APP_ID / VOLC_TTS_ACCESS_TOKEN），无法合成。")
    cluster = os.getenv("VOLC_TTS_CLUSTER", "").strip() or "volcano_tts"
    uid = os.getenv("VOLC_TTS_UID", "").strip() or "opc-agent"
    emotion = os.getenv("VOLC_TTS_EMOTION", "").strip()
    speed_ratio = rate_to_speed_ratio(rate)

    audio_parts: list[bytes] = []
    for segment in segments:
        audio_params: dict[str, object] = {
            "voice_type": speaker_id,
            "encoding": "mp3",
            "rate": 24000,
            "speed_ratio": speed_ratio,
            "bitrate": 160,
        }
        if emotion:
            audio_params["emotion"] = emotion
            audio_params["emotion_scale"] = 4
        payload: dict[str, object] = {
            "app": {"appid": appid, "token": token, "cluster": cluster},
            "user": {"uid": uid},
            "audio": audio_params,
            "request": {
                "reqid": str(uuid.uuid4()),
                "text": segment,
                "text_type": "plain",
                "operation": "submit",
            },
        }
        result = await asyncio.to_thread(_doubao_post_json, payload, token)
        code = result.get("code")
        encoded = result.get("data")
        if code != 3000 or not encoded:
            message = str(result.get("message") or "")[:200]
            raise VoiceUnavailableError(f"豆包语音合成失败（code={code}）：{message or '未知错误'}")
        try:
            audio_parts.append(base64.b64decode(str(encoded)))
        except Exception as exc:
            raise VoiceUnavailableError("豆包语音合成返回的音频数据无法解码。") from exc
    destination.write_bytes(b"".join(audio_parts))


async def _synthesize_segments(segments: list[str], voice_id: str, rate: str, pitch: str, destination: Path) -> None:
    if active_provider() == "doubao":
        await _synthesize_doubao_segments(segments, voice_id, rate, pitch, destination)
    else:
        await _synthesize_edge_segments(segments, voice_id, rate, pitch, destination)


def synthesize_sync(
    text: str,
    voice_key: str | None = None,
    rate: str | None = None,
    pitch: str | None = None,
    out_dir: Path | None = None,
) -> dict[str, object]:
    """同步合成并返回产物信息。供 FastAPI 的同步端点在线程池中调用。"""
    if not is_enabled():
        raise VoiceUnavailableError("后端语音合成已禁用（VOICE_TTS_ENABLED=false）。")

    provider = active_provider()
    if provider == "doubao" and not doubao_configured():
        raise VoiceUnavailableError(
            "未配置豆包凭据，请在 .env 填写 VOLC_TTS_APP_ID 与 VOLC_TTS_ACCESS_TOKEN"
            "（火山引擎控制台创建语音合成应用后获取），或把 VOICE_TTS_PROVIDER 改为 edge。"
        )
    if provider == "edge" and not edge_tts_available():
        raise VoiceUnavailableError("未安装 edge-tts，请先执行 pip install -r requirements.txt。")

    resolved_voice = resolve_voice_key(voice_key)
    resolved_rate = normalize_rate(rate)
    resolved_pitch = normalize_pitch(pitch)
    cleaned = clean_text_for_speech(text)
    if not cleaned:
        raise VoiceValidationError("文本清洗后为空，没有可朗读的内容。")
    if len(cleaned) > MAX_TEXT_CHARS:
        cleaned = cleaned[:MAX_TEXT_CHARS]

    segments = split_text(cleaned)
    speaker_id = _speaker_id_for(resolved_voice)
    key = cache_key("\n".join(segments), resolved_voice, resolved_rate, resolved_pitch)

    target_dir = out_dir or (Path(__file__).resolve().parent.parent / "runs" / "media" / "voice")
    target_dir.mkdir(parents=True, exist_ok=True)
    destination = target_dir / f"{key}.mp3"

    if destination.is_file() and destination.stat().st_size > 0:
        return {
            "filename": destination.name,
            "path": destination,
            "cached": True,
            "provider": provider,
            "voice_key": resolved_voice,
            "voice_id": speaker_id,
            "rate": resolved_rate,
            "pitch": resolved_pitch,
            "segments": len(segments),
            "chars": len(cleaned),
        }

    try:
        asyncio.run(
            asyncio.wait_for(
                _synthesize_segments(segments, speaker_id, resolved_rate, resolved_pitch, destination),
                timeout=75,
            )
        )
    except (TimeoutError, asyncio.TimeoutError) as exc:
        destination.unlink(missing_ok=True)
        raise VoiceUnavailableError(
            "语音合成超时（网络较慢或合成服务不可达），前端会自动回退到浏览器女声。"
        ) from exc
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    if not destination.is_file() or destination.stat().st_size == 0:
        raise VoiceUnavailableError("语音合成失败：未生成音频文件（可能网络不可达合成服务）。")
    return {
        "filename": destination.name,
        "path": destination,
        "cached": False,
        "provider": provider,
        "voice_key": resolved_voice,
        "voice_id": speaker_id,
        "rate": resolved_rate,
        "pitch": resolved_pitch,
        "segments": len(segments),
        "chars": len(cleaned),
    }
