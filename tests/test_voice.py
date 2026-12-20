"""女声 TTS（opc_agent/voice.py + /api/voice/tts）的单元测试。

不访问真实 Edge TTS 网络：合成环节用假实现替换，只验证清洗、分段、
参数校验、缓存键与接口契约。真实音频生成需联网环境手工验证。
"""

from __future__ import annotations

import pytest

from opc_agent import voice


def test_clean_text_strips_markdown_and_urls():
    raw = "# 标题\n请看 [产品页](https://example.com/x) 和 https://example.com/y，代码 `run()` 已省略。\n```\nprint(1)\n```\n- 第一点 | 第二列"
    cleaned = voice.clean_text_for_speech(raw)
    assert "标题" in cleaned
    assert "产品页" in cleaned
    assert "example.com" not in cleaned
    assert "print(1)" not in cleaned
    assert "#" not in cleaned and "|" not in cleaned and "**" not in cleaned
    assert "第一点" in cleaned


def test_split_text_respects_segment_limit():
    text = "第一句用来打招呼，问你最近用得怎么样。" * 30
    segments = voice.split_text(text, max_chars=60)
    assert segments
    assert all(len(segment) <= 60 for segment in segments)
    assert "".join(segments).count("第一句") == 30


def test_split_text_hard_splits_overlong_sentence():
    text = "没有停顿的长句子" * 100
    segments = voice.split_text(text, max_chars=50)
    assert len(segments) > 1
    assert all(len(segment) <= 50 for segment in segments)


def test_voice_presets_are_all_female_chinese():
    assert voice.DEFAULT_VOICE_KEY in voice.VOICES
    for info in voice.VOICES.values():
        assert info["voice_id"].endswith("Neural")
        assert info["locale"].startswith("zh")


def test_resolve_voice_key_rejects_unknown():
    assert voice.resolve_voice_key("xiaohan") == "xiaohan"
    with pytest.raises(voice.VoiceValidationError):
        voice.resolve_voice_key("male-voice")


def test_normalize_rate_and_pitch_clamp_and_validate():
    assert voice.normalize_rate("10%") == "+10%"
    assert voice.normalize_rate("+999%") == "+50%"
    assert voice.normalize_pitch("-2Hz") == "-2Hz"
    assert voice.normalize_pitch("+99Hz") == "+20Hz"
    with pytest.raises(voice.VoiceValidationError):
        voice.normalize_rate("fast")
    with pytest.raises(voice.VoiceValidationError):
        voice.normalize_pitch("high")


def test_cache_key_stable_and_input_sensitive():
    first = voice.cache_key("你好", "xiaoxiao", "+5%", "+0Hz")
    again = voice.cache_key("你好", "xiaoxiao", "+5%", "+0Hz")
    other = voice.cache_key("你好", "xiaohan", "+5%", "+0Hz")
    assert first == again
    assert first != other


def test_synthesize_sync_uses_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(voice, "edge_tts_available", lambda: True)
    monkeypatch.setenv("VOICE_TTS_ENABLED", "true")

    async def fake_synthesize(segments, voice_id, rate, pitch, destination):
        destination.write_bytes(b"fake-mp3:" + voice_id.encode())

    monkeypatch.setattr(voice, "_synthesize_segments", fake_synthesize)

    result = voice.synthesize_sync("你好，这是一款产品。", out_dir=tmp_path)
    assert result["cached"] is False
    assert result["voice_key"] == "xiaoxiao"

    again = voice.synthesize_sync("你好，这是一款产品。", out_dir=tmp_path)
    assert again["cached"] is True
    assert again["filename"] == result["filename"]


def test_synthesize_sync_rejects_empty_after_clean(tmp_path, monkeypatch):
    monkeypatch.setattr(voice, "edge_tts_available", lambda: True)
    with pytest.raises(voice.VoiceValidationError):
        voice.synthesize_sync("```\nonly code\n```", out_dir=tmp_path)

def test_doubao_provider_auto_and_payload(tmp_path, monkeypatch):
    import base64

    monkeypatch.setenv("VOLC_TTS_APP_ID", "test-app")
    monkeypatch.setenv("VOLC_TTS_ACCESS_TOKEN", "test-token")
    monkeypatch.setenv("VOICE_TTS_ENABLED", "true")
    monkeypatch.delenv("VOICE_TTS_PROVIDER", raising=False)
    assert voice.active_provider() == "doubao"
    assert voice.doubao_configured() is True

    captured: dict = {}

    def fake_post(payload, token):
        captured["payload"] = payload
        captured["token"] = token
        return {"code": 3000, "message": "Success", "data": base64.b64encode(b"doubao-mp3").decode()}

    monkeypatch.setattr(voice, "_doubao_post_json", fake_post)
    result = voice.synthesize_sync("你好，这是豆包女声。", out_dir=tmp_path)
    assert result["provider"] == "doubao"
    assert result["voice_id"] == voice.DOUBAO_VOICES["vv"]["voice_id"]
    assert (tmp_path / result["filename"]).read_bytes() == b"doubao-mp3"

    payload = captured["payload"]
    assert payload["app"]["appid"] == "test-app"
    assert payload["app"]["cluster"] == "volcano_tts"
    assert payload["audio"]["voice_type"] == voice.DOUBAO_VOICES["vv"]["voice_id"]
    assert payload["audio"]["encoding"] == "mp3"
    assert payload["request"]["text"].startswith("你好")
    assert captured["token"] == "test-token"


def test_doubao_error_code_raises(tmp_path, monkeypatch):
    monkeypatch.setenv("VOLC_TTS_APP_ID", "test-app")
    monkeypatch.setenv("VOLC_TTS_ACCESS_TOKEN", "bad-token")
    monkeypatch.setenv("VOICE_TTS_ENABLED", "true")
    monkeypatch.delenv("VOICE_TTS_PROVIDER", raising=False)
    monkeypatch.setattr(voice, "_doubao_post_json", lambda payload, token: {"code": 3001, "message": "invalid token"})
    with pytest.raises(voice.VoiceUnavailableError):
        voice.synthesize_sync("你好。", out_dir=tmp_path)


def test_edge_default_when_doubao_not_configured(monkeypatch):
    for key in ("VOLC_TTS_APP_ID", "VOLC_TTS_ACCESS_TOKEN", "VOLC_TTS_TOKEN", "OPENSPEECH_APPID", "OPENSPEECH_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("VOICE_TTS_PROVIDER", raising=False)
    assert voice.active_provider() == "edge"
    assert voice.resolve_voice_key(None) == "xiaoxiao"


def test_webapp_voice_endpoint_contract(monkeypatch):
    from fastapi.testclient import TestClient

    from opc_agent import webapp

    client = TestClient(webapp.app)

    config = client.get("/api/config")
    assert config.status_code == 200
    voice_info = config.json()["voice"]
    assert voice_info["voices"]
    assert any(item["key"] == "xiaoxiao" for item in voice_info["voices"])

    bad_voice = client.post("/api/voice/tts", json={"text": "你好", "voice": "nope"})
    assert bad_voice.status_code == 400

    empty = client.post("/api/voice/tts", json={"text": ""})
    assert empty.status_code == 422
