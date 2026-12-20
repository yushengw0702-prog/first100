"""Single-use local browser handoff. No browser credentials leave Tabbit."""

import re
import os
import secrets
import subprocess
import time
import uuid

import httpx
from fastapi import HTTPException

from . import adaptive

BASE = os.getenv("FIRST100_PUBLIC_ORIGIN", "http://127.0.0.1:8788").rstrip("/")
pending = {}
sessions = {}
PROFILE = re.compile(
    r"https://(?:www\.xiaohongshu\.com/user/profile/[a-fA-F0-9]{24}|www\.douyin\.com/user/[a-zA-Z0-9_-]{10,160})"
)


def check_local(request):
    if (
        request.headers.get("origin") not in {BASE, "http://localhost:8788"}
        or request.headers.get("x-first100-action") != "1"
    ):
        raise HTTPException(403, "请从本机工作台操作")


def launch(uid, kind, rid):
    ticket = secrets.token_urlsafe(32)
    now = time.time()
    for store in (pending, sessions):
        for key in list(store):
            if store[key]["expires"] < now:
                del store[key]
    pending[ticket] = {"uid": uid, "kind": kind, "rid": rid, "expires": now + 45}
    if os.getenv("FIRST100_CLOUD") == "1":
        return ticket
    try:
        subprocess.run(
            [
                "/usr/bin/open",
                "-g",
                "-b",
                "com.tabbit-ai.Tabbit",
                BASE + "/relay.html#" + ticket,
            ],
            timeout=6,
            check=True,
            capture_output=True,
        )
    except (OSError, subprocess.SubprocessError):
        pending.pop(ticket, None)
        raise HTTPException(503, "无法启动页问，请检查本机是否已安装页问。")
    return None


def start_search(d, body, begin, add):
    if (
        not d.get("kit", {}).get("dm")
        or not d.get("promos")
        or (d.get("failed") or {}).get("kind") in {"promo", "media"}
    ):
        raise HTTPException(409, "请先完成宣传素材并核对邀请文案")
    if d.get("outreach", {}).get("state") in {"starting", "running"}:
        raise HTTPException(409, "请等待建联结束")
    if body.get("rev") != d["rev"]:
        raise HTTPException(409, "素材或进度已更新，请核对后重试")
    first = not d.get("recruit_started")
    text = (
        d["plan"]["keywords"]
        if first
        else body.get("keywords") or d["plan"]["keywords"]
    )
    words = list(
        dict.fromkeys(
            w.strip()[:32] for w in re.split(r"[,，、\n；;]", str(text)) if w.strip()
        )
    )[:3]
    rid = str(uuid.uuid4())
    add(d, "确认宣传素材，开始招募。" if first else "继续补检相关候选。", "user")
    begin(d, {"id": rid, "words": words, "adaptive": True})
    d["recruit_started"] = True
    d["browser"].update(relay=True, note="正在后台连接页问")
    return launch(d["id"], "browser", rid)


def invite_text(d, public):
    dm = d.get("kit", {}).get("dm", "").strip()
    if public.startswith("https://") and not re.search(
        r"localhost|127\.0\.0\.1|\[::1\]", public
    ):
        return " ".join(dm.split()) + " 体验链接 " + public + "/i/" + d["token"]
    return dm


def check_public_invite(d, public):
    """Check the published page and the read-only join API before dispatch."""
    if not public:
        return
    error = HTTPException(
        503, "公网体验地址暂不可用，已暂停发送，请检查受访服务及公网通道。"
    )
    if not public.startswith("https://"):
        raise error
    try:
        with httpx.Client(timeout=10, follow_redirects=False) as client:
            page = client.get(public + "/participant.html")
            if page.status_code != 200 or 'src="participant.js"' not in page.text:
                raise error
            invite = client.get(public + "/i/" + d["token"])
            if (
                invite.status_code != 302
                or invite.headers.get("location") != "/participant.html#" + d["token"]
            ):
                raise error
            info = client.get(public + "/join/" + d["token"])
            if info.status_code != 200 or info.json().get("name") != d["plan"]["name"]:
                raise error
    except (httpx.HTTPError, ValueError, AttributeError):
        raise error from None


def eligible(d):
    return [
        r
        for r in adaptive.candidates(d)
        if r["status"] in {"待复核", "已复核"}
        and r.get("delivery") in (None, "未发送")
        and PROFILE.fullmatch(r["profile"])
        and not r["key"].startswith("sample:")
    ]


def start_outreach(d, body, public, add):
    if (
        not d.get("recruit_started")
        or d.get("browser", {}).get("state") != "done"
        or len(adaptive.candidates(d)) < d["plan"]["count"]
        or d.get("outreach", {}).get("state") in {"starting", "running"}
    ):
        raise HTTPException(409, "尚未完成招募，或已启动过建联")
    recipients = {r["key"]: r for r in eligible(d)}
    keys = body.get("keys")
    msg = invite_text(d, public)
    if (
        body.get("rev") != d["rev"]
        or not msg
        or body.get("message") != msg
        or not isinstance(keys, list)
        or not keys
        or len(keys) > d["plan"]["count"]
        or not all(isinstance(k, str) and k in recipients for k in keys)
        or len(set(keys)) != len(keys)
        or re.search(r"localhost|127\.0\.0\.1|\[::1\]", msg)
    ):
        raise HTTPException(409, "请重新核对名单与邀请，不能包含本机地址")
    rid = str(uuid.uuid4())
    if d.get("outreach"):
        d.setdefault("outreach_history", []).append(d["outreach"])
    d["outreach"] = {
        "id": rid,
        "state": "starting",
        "stamp": time.time(),
        "keys": keys,
        "message": msg,
        "sent": 0,
    }
    add(d, f"开始建联，向已选的 {len(keys)} 位候选发送一对一邀请。", "user")
    return launch(d["id"], "outreach", rid)


def resolve(body, get, save, add):
    now = time.time()
    token = str(body.get("ticket", ""))
    claim = body.get("action") == "claim"
    data = pending.pop(token, None) if claim else sessions.get(token)
    if not data or data["expires"] < now:
        raise HTTPException(409, "本次连接已失效")
    d = get(data["uid"])
    kind = data["kind"]
    run = d.get(kind, {})
    if (
        d["status"] != "active"
        or data["rid"] != run.get("id")
        or run.get("state") != ("starting" if claim else "running")
    ):
        raise HTTPException(409, "本任务已停止")
    if claim:
        run.update(state="running", stamp=now)
        add(
            d,
            "页问已连接，正在后台执行"
            + ("检索。" if kind == "browser" else "已确认的建联任务。"),
            "tool",
        )
        if kind == "browser":
            run["note"] = "页问已连接"
            save(d)
            return {
                "kind": kind,
                "uid": d["id"],
                "id": run["id"],
                "words": run["words"],
            }
        token = secrets.token_urlsafe(32)
        sessions[token] = data | {"expires": now + 900, "index": 0}
        save(d)
        return {"kind": kind, "ticket": token}
    i = data["index"]
    key = run["keys"][i]
    row = next(r for r in d["leads"] if r["key"] == key)
    action = body.get("action")
    if action == "next" and not data.get("issued") and row in eligible(d):
        data["issued"] = True
        run["stamp"] = now
        save(d)
        return {
            "profile": row["profile"],
            "name": row["name"],
            "key": key,
            "message": run["message"],
        }
    if not data.get("issued") or body.get("key") != key:
        raise HTTPException(409, "建联顺序无效")
    if action == "permit" and row in eligible(d):
        row["delivery"] = "发送待核实"
        row.pop("delivery_note", None)
        save(d)
        return {"ok": True}
    if action != "receipt":
        raise HTTPException(409, "无法重复发送")
    if row.get("delivery") == "发送待核实" and body.get("sent") is True:
        row.update(delivery="已发送", status="已邀请")
        run["sent"] += 1
    elif row.get("delivery") in (None, "未发送"):
        row["delivery"] = "未发送"
    row["delivery_note"] = str(body.get("note", ""))[:90]
    run["stamp"] = now
    data.update(index=i + 1, issued=False)
    stop = body.get("blocked") or i + 1 == len(run["keys"])
    if stop:
        run["state"] = "stopped" if body.get("blocked") else "done"
        sessions.pop(token, None)
        add(
            d,
            f"本批建联结束，确认发送 {run['sent']} / {len(run['keys'])} 条。其余请查看逐人回执，不会自动重发。",
        )
    save(d)
    return {"done": bool(stop)}
