"""Optional participant-only relay. Keep the management server on loopback."""

import os
import re
import time
from collections import deque
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse

from .config import load_env_file

load_env_file()
WEB = Path(__file__).resolve().parents[1] / "validation"
BACKEND = os.getenv("STUDY_BACKEND", "http://127.0.0.1:8788")
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


# Keep temporary invite traffic bounded without logging visitor addresses or tokens.
activity = {}


@app.middleware("http")
async def participant_limits(request: Request, call_next):
    if request.method == "POST":
        now = time.monotonic()
        address = request.headers.get("cf-connecting-ip") or (
            request.client.host if request.client else "unknown"
        )
        for key, maximum in (("*", 180), (address, 55)):
            window = activity.setdefault(key, deque())
            while window and window[0] <= now - 60:
                window.popleft()
            if len(window) >= maximum:
                return Response(status_code=429, headers={"Retry-After": "60"})
            window.append(now)
        if len(activity) > 256:
            for key in list(activity):
                if not activity[key] or activity[key][-1] < now - 60:
                    del activity[key]
    response = await call_next(request)
    response.headers.update(
        {
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
            "X-Robots-Tag": "noindex, nofollow",
            "X-Content-Type-Options": "nosniff",
        }
    )
    return response


@app.get("/i/{token}")
def invitation(token: str):
    # A path survives clients that truncate URL fragments in messages.
    if not re.fullmatch(r"[a-zA-Z0-9_-]{28}", token):
        raise HTTPException(404)
    return RedirectResponse(
        "/participant.html#" + token,
        status_code=302,
        headers={"Cache-Control": "no-store"},
    )


@app.get("/{asset}")
def files(asset: str):
    if asset not in {
        "participant.html",
        "participant.js",
        "participant.css",
        "participant-voice.css",
        "participant-realtime.css",
        "participant-study.css",
        "participant-journey.css",
        "participant-audio.js",
        "participant-input.js",
        "style.css",
        "art.js",
        "CDotsStrong.woff2",
        "C82.woff2",
        "CMono.woff2",
    }:
        raise HTTPException(404)
    return FileResponse(
        WEB / asset,
        headers={"Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY"},
    )


@app.api_route("/join/{token}", methods=["GET"])
@app.api_route("/join/{token}/{step}", methods=["POST"])
async def forward(request: Request, token: str, step: str = ""):
    if not re.fullmatch(r"[\w-]{28}", token) or step not in {
        "",
        "question",
        "submit",
        "submit-video",
        "speech",
        "speech-stream",
        "recognize",
    }:
        raise HTTPException(404)
    limit = {"submit-video": 49 * 1024**2, "recognize": 1024000}.get(step, 128000)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > limit:
            raise HTTPException(413)
        data.extend(chunk)
    if step == "speech-stream":
        from fastapi.responses import StreamingResponse

        client = httpx.AsyncClient(timeout=90, trust_env=False)
        stream = client.stream(
            request.method,
            BACKEND + "/join/" + token + "/" + step,
            headers={"Content-Type": "application/json"},
            content=bytes(data),
        )
        result = await stream.__aenter__()

        async def chunks():
            try:
                async for chunk in result.aiter_bytes():
                    yield chunk
            finally:
                await stream.__aexit__(None, None, None)
                await client.aclose()

        return StreamingResponse(
            chunks(),
            status_code=result.status_code,
            media_type=result.headers.get("content-type", "audio/mpeg"),
            headers={"Cache-Control": "no-store"},
        )
    async with httpx.AsyncClient(timeout=90, trust_env=False) as client:
        result = await client.request(
            request.method,
            BACKEND + "/join/" + token + ("/" + step if step else ""),
            headers={
                "Content-Type": request.headers.get("content-type", "application/json")
            },
            content=bytes(data),
        )
    return Response(
        result.content,
        status_code=result.status_code,
        media_type=result.headers.get("content-type", "application/json"),
        headers={"Cache-Control": "no-store"},
    )
