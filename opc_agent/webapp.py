from __future__ import annotations

import json
import os
import queue
import re
import io
import threading
import time
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

from . import voice as voice_module
from .douyin_login import DouyinLoginManager
from .assistant import (
    PROJECT_NAME,
    AgentConfigurationError,
    AgentTurnError,
    AssistantConfig,
    iter_agent_turn,
    reset_progress_sink,
    run_agent_turn,
    set_progress_sink,
    tool_catalog,
)
from .config import PROJECT_ROOT, load_env_file

WEB_DIR = PROJECT_ROOT / "web"
MEDIA_DIR = PROJECT_ROOT / "runs" / "media"
UPLOAD_DIR = MEDIA_DIR / "uploads"
VOICE_DIR = MEDIA_DIR / "voice"
PUBLISHED_DIR = PROJECT_ROOT / "runs" / "published"
MAX_UPLOAD_BYTES = 8 * 1024 * 1024
ALLOWED_UPLOAD_TYPES = {"image/png", "image/jpeg", "image/webp"}

SUGGESTIONS = [
    {
        "label": "语音访谈体验产品",
        "prompt": (
            "请进入语音访谈模式，像真人访谈员一样向我提问来了解我使用某款产品的体验："
            "一次只问一个具体问题，语言口语化、简短，先回应我刚说的内容，再追问一个细节"
            "（哪一步、当时在做什么、为什么会这样）。不要列长清单，不要用表格。"
            "现在先问我：你最近一次用得不顺手的产品是什么，当时卡在哪一步？"
        ),
    },
    {
        "label": "筛选样例评论",
        "prompt": "请用 offline 模式筛选 data/sample_comments.csv，然后总结漏斗、分档和 A 档用户。",
    },
    {
        "label": "生成用户画像",
        "prompt": "请根据 runs/demo 的用户数据生成 3 个用户画像，并说明这是探索性假设；样本不足时要标注。",
    },
    {
        "label": "演示平台检索",
        "prompt": (
            "请用 social_search 对 data/social_search_demo.csv 里「通勤咖啡」「办公室咖啡」的抖音和小红书演示数据做检索总结；"
            "明确说明这是导入的演示数据，不是实时平台检索。"
        ),
    },
    {
        "label": "实时检索抖音/小红书",
        "prompt": (
            "请用 social_search 联网搜索抖音和小红书上关于「通勤咖啡」的公开作品，每个平台最多 3 条，"
            "给出标题、链接和摘要；说明这是公开网页检索结果，需要人工核验。"
        ),
    },
    {
        "label": "生成样例宣传图",
        "prompt": (
            "请用 data/sample_product.png 生成宣传图：产品名 MELLOW 修护面霜，产品信息：轻盈不黏腻的日常修护面霜，"
            "主打屏障修护与长效保湿，适合换季干燥时使用，品牌 MELLOW，风格 editorial。"
        ),
    },
    {
        "label": "生成海报与宣传视频",
        "prompt": (
            "请用 data/sample_product.png 生成产品海报和 30 秒宣传视频：产品名 MELLOW 修护面霜，"
            "产品信息：轻盈不黏腻的日常修护面霜，主打屏障修护与长环保湿，适合换季干燥时使用，"
            "品牌 MELLOW，语言 zh-CN，风格 editorial，行动号召「了解修护方案」。"
        ),
    },
    {
        "label": "拉取关键词用户信息",
        "prompt": (
            "请用 search_social_users 检索关键词「通勤咖啡」在抖音和小红书下的用户信息，每平台最多 3 条作品，"
            "联网补全公开主页；汇总昵称、粉丝数、匹配关键词和代表作品，并说明这是公开检索结果、需要人工核验。"
        ),
    },
    {
        "label": "生成草稿（示例品牌）",
        "prompt": (
            "请为 runs/demo-outreach 中已通过复核的候选生成私信草稿："
            "使用 config/brand.example.json 和 offline 模式，告诉我输出位置，不要发送。"
        ),
    },
]


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=12000)
    thread_id: str | None = None
    api_key: str | None = None
    model: str | None = None
    base_url: str | None = None
    # 生图链路专用（宣传图/海报/宣传视频），留空时沿用通用配置
    image_api_key: str | None = None
    image_model: str | None = None
    image_base_url: str | None = None
    # 信息抓取链路专用（social_search / search_social_users），留空时沿用通用配置
    search_api_key: str | None = None
    search_model: str | None = None
    search_base_url: str | None = None
    attachments: list[str] = Field(default_factory=list, max_length=4)


class ChatResponse(BaseModel):
    thread_id: str
    reply: str
    events: list[dict[str, Any]] = Field(default_factory=list)
    media: list[str] = Field(default_factory=list)


def _ndjson_line(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, default=str) + "\n"


def _iter_with_heartbeat(source: Any, interval: float = 2.0):
    """Run a sync iterator in a worker thread and emit heartbeat events while it is busy."""
    events: queue.Queue = queue.Queue()

    def worker() -> None:
        token = set_progress_sink(lambda payload: events.put(("item", payload)))
        try:
            for item in source:
                events.put(("item", item))
            events.put(("end", None))
        except BaseException as exc:  # pass the exception back to the streaming generator
            events.put(("error", exc))
        finally:
            reset_progress_sink(token)

    threading.Thread(target=worker, name="opc-chat-stream", daemon=True).start()
    while True:
        try:
            kind, payload = events.get(timeout=interval)
        except queue.Empty:
            yield {"type": "heartbeat", "ts": time.time()}
            continue
        if kind == "item":
            yield payload
        elif kind == "error":
            raise payload
        else:
            break

class TtsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=6000)
    voice: str | None = None
    rate: str | None = None
    pitch: str | None = None


class DouyinLoginStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    headless: bool | None = None


def _redact(text: str, config: AssistantConfig) -> str:
    redacted = text
    for secret in (
        config.api_key,
        config.image_api_key,
        config.search_api_key,
        os.getenv("OPENAI_API_KEY"),
        os.getenv("IMAGE_API_KEY"),
        os.getenv("SEARCH_API_KEY"),
    ):
        if secret:
            redacted = redacted.replace(secret, "***")
    return redacted


def _augment_with_attachments(message: str, attachments: list[str]) -> str:
    if not attachments:
        return message
    uploads_root = UPLOAD_DIR.resolve()
    project_root = PROJECT_ROOT.resolve()
    lines: list[str] = []
    for raw in attachments:
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate = project_root / candidate
        resolved = candidate.resolve()
        if uploads_root not in resolved.parents:
            raise HTTPException(status_code=400, detail="附件路径不合法。")
        if not resolved.is_file():
            raise HTTPException(status_code=400, detail="附件不存在。")
        relative = resolved.relative_to(project_root).as_posix()
        lines.append(f"- {relative}（图片 URL：/media/uploads/{resolved.name}）")
    return (
        message
        + "\n\n[用户上传的图片附件]\n"
        + "\n".join(lines)
        + "\n如需根据附件生成宣传图，请调用 generate_promo_image；如需海报和宣传视频，请调用 generate_launch_media。image_path 使用上面的运行路径。"
    )


def create_app(
    default_config: AssistantConfig | None = None,
    *,
    runner: Callable[[AssistantConfig, str, str], dict[str, Any]] | None = None,
    stream_runner: Callable[[AssistantConfig, str, str], Any] | None = None,
    douyin_login_manager: DouyinLoginManager | None = None,
) -> FastAPI:
    load_env_file()
    config = default_config or AssistantConfig.from_env()
    require_user_key = os.getenv("WEB_REQUIRE_USER_KEY", "").strip().lower() in {"1", "true", "yes", "on"}
    run_turn = runner or run_agent_turn
    run_stream = stream_runner or iter_agent_turn
    douyin_login = douyin_login_manager or DouyinLoginManager()
    app = FastAPI(
        title=f"{PROJECT_NAME} · LangGraph",
        description="OPC 评论线索与人工确认外联的项目助理。",
        docs_url=None,
        redoc_url=None,
    )
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    PUBLISHED_DIR.mkdir(parents=True, exist_ok=True)
    origins = [item.strip() for item in os.getenv("WEB_ALLOWED_ORIGINS", "").split(",") if item.strip()]
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=False,
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type"],
        )

    try:
        catalog = tool_catalog(config)
    except Exception:
        catalog = []

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "name": PROJECT_NAME}

    @app.get("/api/config")
    def public_config() -> dict[str, Any]:
        return {
            "name": PROJECT_NAME,
            "default_model": config.model,
            "default_base_url": config.base_url,
            "server_api_key_configured": bool(config.api_key),
            "default_image_model": config.image_model,
            "default_image_base_url": config.image_base_url,
            "image_api_key_configured": bool(config.image_api_key),
            "default_search_model": config.search_model,
            "default_search_base_url": config.search_base_url,
            "search_api_key_configured": bool(config.search_api_key),
            "user_api_key_required": require_user_key,
            "tools": catalog,
            "suggestions": SUGGESTIONS,
            "voice": {
                "enabled": voice_module.is_enabled(),
                "provider": voice_module.active_provider(),
                "available": voice_module.provider_available(),
                "doubao_configured": voice_module.doubao_configured(),
                "default_voice": voice_module.default_voice_key(),
                "voices": voice_module.list_voices(),
            },
            "douyin_login": {
                "profile_dir": "runs/douyin-profile",
                "state": douyin_login.snapshot()["state"],
            },
            "notice": "不会自动发送私信；外部联系前必须由人工复核候选与草稿。公开发布页需用户明确授权，不会自动登录或发帖到第三方社交账号。",
        }

    @app.post("/api/voice/tts")
    def synthesize_voice(request: TtsRequest) -> dict[str, Any]:
        """把文本合成中文女声 MP3 并缓存在 runs/media/voice/，前端播放返回的 url。

        同步端点：FastAPI 会在线程池执行，内部的 asyncio.run 合成不阻塞事件循环。
        edge-tts 未安装或合成服务不可达时返回 503，前端自动回退浏览器自带语音。
        """
        try:
            result = voice_module.synthesize_sync(
                request.text,
                voice_key=request.voice,
                rate=request.rate,
                pitch=request.pitch,
                out_dir=VOICE_DIR,
            )
        except voice_module.VoiceValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except voice_module.VoiceUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except Exception as exc:
            detail = _redact(f"语音合成失败：{type(exc).__name__}: {exc}", config)
            raise HTTPException(status_code=503, detail=detail) from exc
        return {
            "url": f"/media/voice/{result['filename']}",
            "cached": bool(result["cached"]),
            "provider": result.get("provider"),
            "voice_key": result["voice_key"],
            "voice_id": result["voice_id"],
            "rate": result["rate"],
            "pitch": result["pitch"],
            "segments": int(result["segments"]),
            "chars": int(result["chars"]),
        }

    def _prepare_chat(request: ChatRequest) -> tuple[str, AssistantConfig, str]:
        thread_id = (request.thread_id or "").strip() or uuid4().hex
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", thread_id):
            raise HTTPException(status_code=400, detail="thread_id 格式不合法。")
        effective = config.with_overrides(
            api_key=request.api_key,
            model=request.model,
            base_url=request.base_url,
            image_api_key=request.image_api_key,
            image_model=request.image_model,
            image_base_url=request.image_base_url,
            search_api_key=request.search_api_key,
            search_model=request.search_model,
            search_base_url=request.search_base_url,
        )
        if require_user_key and not (request.api_key or "").strip():
            raise HTTPException(
                status_code=400,
                detail="本服务要求每个请求自己提供 API Key，请在设置中填写你的 API Key。",
            )
        if not effective.api_key:
            raise HTTPException(
                status_code=400,
                detail="还没有可用的 API Key。请在右上角设置中填写你的 API Key。",
            )
        if not effective.model:
            raise HTTPException(
                status_code=400,
                detail="还没有指定模型。请在设置中填写模型名。",
            )
        augmented_message = _augment_with_attachments(request.message, request.attachments)
        return thread_id, effective, augmented_message

    @app.post("/api/douyin/login/start")
    async def douyin_login_start(request: DouyinLoginStartRequest) -> dict[str, Any]:
        """后台无头浏览器打开抖音登录页并生成二维码截图（前端展示扫码）。"""
        return await douyin_login.start(headless=request.headless)

    @app.get("/api/douyin/login/status")
    async def douyin_login_status() -> dict[str, Any]:
        return await douyin_login.status()

    @app.post("/api/douyin/login/refresh")
    async def douyin_login_refresh() -> dict[str, Any]:
        """二维码过期或需要重扫时，重新开始一次登录会话。"""
        return await douyin_login.refresh()

    @app.get("/media/douyin-login/{filename}", include_in_schema=False)
    def douyin_login_qr_image(filename: str) -> FileResponse:
        """返回登录二维码截图（优先于 /media 静态挂载，兼容自定义媒体目录）。"""
        if not re.fullmatch(r"qr-\d+\.png", filename):
            raise HTTPException(status_code=404, detail="二维码不存在。")
        path = douyin_login.media_dir / filename
        if not path.is_file():
            raise HTTPException(status_code=404, detail="二维码不存在。")
        return FileResponse(path, media_type="image/png")

    @app.post("/api/douyin/login/stop")
    async def douyin_login_stop() -> dict[str, Any]:
        return await douyin_login.stop()

    @app.post("/api/chat", response_model=ChatResponse)
    def chat(request: ChatRequest) -> ChatResponse:
        thread_id, effective, augmented_message = _prepare_chat(request)
        try:
            result = run_turn(effective, augmented_message, thread_id)
        except HTTPException:
            raise
        except AgentConfigurationError as exc:
            raise HTTPException(status_code=400, detail=_redact(str(exc), effective)) from exc
        except AgentTurnError as exc:
            raise HTTPException(status_code=502, detail=_redact(str(exc), effective)) from exc
        except Exception as exc:
            detail = _redact(f"助理调用失败：{type(exc).__name__}: {exc}", effective)
            raise HTTPException(status_code=500, detail=detail) from exc
        return ChatResponse(
            thread_id=thread_id,
            reply=str(result.get("reply") or ""),
            events=list(result.get("events") or []),
            media=list(result.get("media") or []),
        )

    @app.post("/api/chat/stream")
    def chat_stream(request: ChatRequest) -> StreamingResponse:
        thread_id, effective, augmented_message = _prepare_chat(request)

        def event_stream():
            yield _ndjson_line({"type": "start", "thread_id": thread_id, "ts": time.time()})
            try:
                for item in _iter_with_heartbeat(run_stream(effective, augmented_message, thread_id)):
                    yield _ndjson_line(item)
            except AgentConfigurationError as exc:
                yield _ndjson_line({"type": "error", "detail": _redact(str(exc), effective)})
            except AgentTurnError as exc:
                yield _ndjson_line({"type": "error", "detail": _redact(str(exc), effective)})
            except Exception as exc:
                detail = _redact(f"助理调用失败：{type(exc).__name__}: {exc}", effective)
                yield _ndjson_line({"type": "error", "detail": detail})

        return StreamingResponse(
            event_stream(),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/upload")
    async def upload_image(file: UploadFile = File(...)) -> dict[str, Any]:
        data = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="图片不能超过 8 MB。")
        try:
            image = Image.open(io.BytesIO(data))
            image.verify()
            image = Image.open(io.BytesIO(data))
            format_name = str(image.format or "").upper()
            dimensions = image.size
        except Exception as exc:
            raise HTTPException(status_code=400, detail="只支持有效的 PNG/JPG/WebP 图片。") from exc
        extension = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}.get(format_name)
        if extension is None:
            raise HTTPException(status_code=400, detail="只支持有效的 PNG/JPG/WebP 图片。")
        if dimensions[0] * dimensions[1] > 40_000_000:
            raise HTTPException(status_code=413, detail="图片尺寸过大。")
        filename = f"{uuid4().hex}{extension}"
        destination = UPLOAD_DIR / filename
        destination.write_bytes(data)
        return {
            "path": destination.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix(),
            "url": f"/media/uploads/{filename}",
            "name": file.filename or filename,
            "size": len(data),
        }

    if WEB_DIR.exists():
        app.mount("/assets", StaticFiles(directory=WEB_DIR), name="assets")
    app.mount("/media", StaticFiles(directory=MEDIA_DIR), name="media")
    app.mount("/published", StaticFiles(directory=PUBLISHED_DIR), name="published")

    if WEB_DIR.exists():

        @app.get("/", include_in_schema=False)
        def index() -> FileResponse:
            return FileResponse(WEB_DIR / "index.html")
    else:

        @app.get("/", include_in_schema=False)
        def index_missing() -> dict[str, Any]:
            return {"name": PROJECT_NAME, "message": "前端文件 web/index.html 尚未生成。"}

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.getenv("WEB_HOST", "127.0.0.1"),
        port=int(os.getenv("WEB_PORT", "8787")),
        log_level="info",
    )
