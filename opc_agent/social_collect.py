"""站内抖音 / 小红书评论采集（CDP 版）.

从 D:/黑客松/xhs-link-test/collect_xhs.py 与 D:/黑客松/tmp_douyin_scrape.py
“正式搬进来”：参数化关键词 / 平台 / 数量，产出统一的 comments CSV。

前置：本机 web-access CDP 代理 http://localhost:3456 + 已登录的 Edge 会话。
只读公开页面，不绕过登录/验证码。不可用时 check_collector_available() 会
返回 False 并给出“需要登录态/采集服务未启动”的明确提示——调用方不得退回到
web_search_preview 假装是站内搜索。
"""
from __future__ import annotations

import csv
import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

CDP_BASE = os.getenv("SOCIAL_COLLECT_CDP_URL", "http://localhost:3456").rstrip("/")
PLATFORM_LABELS = {"douyin": "抖音", "xiaohongshu": "小红书"}
PLATFORM_ALIASES = {
    "douyin": "douyin", "dy": "douyin", "抖音": "douyin",
    "xiaohongshu": "xiaohongshu", "xhs": "xiaohongshu", "小红书": "xiaohongshu",
}
XHS_COMMENT_FIELDS = [
    "user_id", "nickname", "content", "comment_time", "source_url", "ip_location",
    "original_comment_id", "post_title", "is_reply", "likes", "comment_time_raw",
    "parent_comment_id", "search_keyword", "note_like", "note_collect", "note_comment",
]
DOUYIN_COMMENT_FIELDS = [
    "user_id", "nickname", "content", "comment_time", "source_url", "ip_location",
    "original_comment_id", "video_title", "is_reply", "likes", "comment_time_raw",
]


class SocialCollectError(RuntimeError):
    """站内采集失败（CDP 不可用、页面不可达、未登录等）。"""


def normalize_platform(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text in PLATFORM_ALIASES:
        return PLATFORM_ALIASES[text]
    raise SocialCollectError(f"不支持的平台：{value!r}（可选 douyin / xiaohongshu）")


def normalize_platforms(values: list[str] | tuple[str, ...] | None) -> list[str]:
    if not values:
        return ["xiaohongshu", "douyin"]
    result: list[str] = []
    for value in values:
        platform = normalize_platform(value)
        if platform not in result:
            result.append(platform)
    return result


# ---------------------------------------------------------------------------
# CDP 代理最小客户端（http://localhost:3456）
# ---------------------------------------------------------------------------


def _http_json(url: str, timeout: float = 5.0) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def check_collector_available(timeout: float = 3.0) -> dict[str, Any]:
    """检查 CDP 代理和已登录 Edge 会话是否可用。"""
    try:
        health = _http_json(CDP_BASE + "/health", timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        return {
            "available": False,
            "reason": "cdp_unreachable",
            "message": (
                "需要登录态/采集服务未启动：本机 CDP 代理 http://localhost:3456 不可用。"
                "请先启动已登录 Edge 的 web-access CDP 代理后再试。"
                f"（{type(exc).__name__}: {exc}）"
            ),
        }
    if not health.get("connected"):
        return {
            "available": False,
            "reason": "cdp_not_connected",
            "message": "需要登录态/采集服务未启动：CDP 代理已启动但没有连接浏览器（connected=false）。请确认已登录的 Edge 已开启远程调试。",
        }
    browser = health.get("browser") or {}
    return {
        "available": True,
        "browser": browser.get("label") or browser.get("id") or "edge",
        "sessions": health.get("sessions"),
    }


def _cdp_post(path: str, body: str, timeout: float = 120.0) -> str:
    req = urllib.request.Request(CDP_BASE + path, data=body.encode("utf-8"), method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def _cdp_get(path: str, timeout: float = 30.0) -> str:
    with urllib.request.urlopen(CDP_BASE + path, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def _new_tab(url: str) -> str:
    raw = _cdp_post("/new", url, timeout=180.0)
    data = json.loads(raw)
    target = str(data.get("targetId") or "")
    if not target:
        raise SocialCollectError(f"CDP 新建标签页失败：{raw[:200]}")
    return target


def _close_tab(target: str) -> None:
    try:
        _cdp_get("/close?target=" + urllib.parse.quote(target), timeout=15.0)
    except Exception:  # noqa: BLE001
        pass


def _navigate(target: str, url: str) -> None:
    _cdp_post("/navigate?target=" + urllib.parse.quote(target), url, timeout=120.0)


def _info(target: str) -> dict[str, Any]:
    return _http_json(CDP_BASE + "/info?target=" + urllib.parse.quote(target), timeout=30.0)


def _eval(target: str, expression: str, timeout: float = 90.0) -> Any:
    raw = _cdp_post("/eval?target=" + urllib.parse.quote(target), expression, timeout=timeout)
    data = json.loads(raw)
    if data.get("error"):
        raise SocialCollectError(f"CDP eval 失败：{data.get('error')}")
    return data.get("value")


def _eval_json(target: str, expression: str, timeout: float = 90.0) -> Any:
    value = _eval(target, expression, timeout=timeout)
    if isinstance(value, str):
        return json.loads(value)
    return value


def _to_int(text: Any) -> int:
    s = str(text or "").replace(",", "").strip()
    m = re.search(r"(\d+(?:\.\d+)?)\s*万", s)
    if m:
        return int(float(m.group(1)) * 10000)
    m = re.search(r"\d+", s)
    return int(m.group(0)) if m else 0


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


# ---------------------------------------------------------------------------
# 小红书：搜索 → 卡片 → 笔记 → 评论 → CSV
# ---------------------------------------------------------------------------

XHS_EXTRACT_JS = "(() => {\n  const norm = (s) => (s || '').replace(/\\s+/g, ' ').trim();\n  const parseCount = (s) => {\n    s = norm(s);\n    if (!s || s === '赞' || s === '回复') return 0;\n    if (s.includes('万')) return Math.round(parseFloat(s) * 10000);\n    if (/^\\d+$/.test(s)) return parseInt(s, 10);\n    return 0;\n  };\n  const text = (e) => (e ? norm(e.innerText) : '');\n  const noteId = (location.pathname.match(/\\/explore\\/([0-9a-f]+)/) || [])[1] || '';\n  const note = {\n    note_id: noteId,\n    note_url: location.href,\n    note_title: text(document.querySelector('#detail-title')) || document.title.replace(/\\s*-\\s*小红书\\s*$/, ''),\n    note_desc: text(document.querySelector('#noteContainer .note-content .desc')),\n    note_author: text(document.querySelector('#noteContainer .author .name')),\n    note_author_url: (document.querySelector('#noteContainer .author') || {}).href || '',\n    note_date: text(document.querySelector('#noteContainer .note-content .bottom-container .date')),\n    note_like: parseCount(text(document.querySelector('#noteContainer .interact-container .like-wrapper .count'))),\n    note_collect: parseCount(text(document.querySelector('#noteContainer .interact-container .collect-wrapper .count'))),\n    note_comment: parseCount(text(document.querySelector('#noteContainer .interact-container .chat-wrapper .count'))),\n    comment_total_text: (document.body.innerText.match(/共\\s*\\d+\\s*条评论/) || [''])[0],\n  };\n  const comments = [...document.querySelectorAll('#noteContainer .comment-item')].map((e) => {\n    let parentId = null;\n    if (e.classList.contains('comment-item-sub')) {\n      const pc = e.closest('.parent-comment');\n      const root = pc ? pc.querySelector('.comment-item:not(.comment-item-sub)') : null;\n      if (root) parentId = (root.id || '').replace(/^comment-/, '') || null;\n    }\n    const nameA = e.querySelector('a.name');\n    const dateEl = e.querySelector('.date');\n    const locEl = e.querySelector('.location');\n    let timeRaw = dateEl ? dateEl.innerText.trim() : '';\n    if (locEl && timeRaw.endsWith(locEl.innerText.trim())) {\n      timeRaw = timeRaw.slice(0, -locEl.innerText.trim().length).trim();\n    }\n    return {\n      comment_id: (e.id || '').replace(/^comment-/, ''),\n      parent_comment_id: parentId,\n      is_reply: e.classList.contains('comment-item-sub'),\n      nickname: text(nameA),\n      user_id: nameA ? nameA.getAttribute('data-user-id') || '' : '',\n      user_profile_url: nameA ? nameA.getAttribute('href') || '' : '',\n      content: text(e.querySelector('.note-text')),\n      comment_time_raw: timeRaw,\n      ip_location: locEl ? locEl.innerText.trim() : '',\n      likes: parseCount(text(e.querySelector('.like .count'))),\n      reply_count: parseCount(text(e.querySelector('.reply .count'))),\n      is_author: !!e.querySelector('.tag'),\n    };\n  });\n  return JSON.stringify({ note, comments });\n})()\n"

XHS_SEARCH_CARDS_JS = r"""JSON.stringify([...document.querySelectorAll('section.note-item')].map((s, i) => {
  const a = s.querySelector('a.cover') || s.querySelector('a[href*="/search_result/"]') || s.querySelector('a[href*="/explore/"]');
  const href = a ? a.href : '';
  const m = (href.match(/search_result\/([0-9a-f]{24})/) || href.match(/explore\/([0-9a-f]{24})/) || []);
  const t = (s.innerText || '').replace(/\n+/g, ' | ').trim();
  const likeEl = s.querySelector('.like-wrapper .count, .count');
  return {i, href, note_id: m[1] || '', text: t.slice(0, 300), like_text: likeEl ? likeEl.innerText.trim() : ''};
}))"""

XHS_STATS_JS = r"""JSON.stringify((() => {
  const s = document.querySelector('.note-scroller');
  const d = window.__INITIAL_STATE__?.note?.noteDetailMap?.[location.pathname.split('/').pop()]?.comments;
  return {
    title: document.title, url: location.href, ready: document.readyState,
    n: document.querySelectorAll('#noteContainer .comment-item').length,
    more: document.querySelectorAll('#noteContainer .show-more').length,
    totalText: (document.body.innerText.match(/共\s*\d+\s*条评论/) || [''])[0] || '',
    stateTop: d ? d.list.length : null,
    stateHasMore: d ? !!d.hasMore : null,
    stateLoading: d ? !!d.loading : null,
    scrollTop: s ? Math.round(s.scrollTop) : null,
    scrollHeight: s ? s.scrollHeight : null,
  };
})())"""


def _xhs_wait_for_note(target: str, note_id: str, timeout: float = 45.0) -> dict[str, Any]:
    deadline = time.time() + timeout
    last: dict[str, Any] = {}
    while time.time() < deadline:
        try:
            last = _info(target)
            if note_id in str(last.get("url", "")) and last.get("ready") == "complete" and "explore" in str(last.get("url", "")):
                return last
        except Exception:  # noqa: BLE001
            pass
        _sleep(0.7)
    raise TimeoutError(f"note {note_id} did not load: {last}")


def _xhs_expand_replies(target: str, max_rounds: int = 20) -> int:
    total = 0
    for _ in range(max_rounds):
        n = int(_eval(target, "document.querySelectorAll('#noteContainer .show-more').length") or 0)
        if not n:
            break
        _eval(target, "(()=>{const a=[...document.querySelectorAll('#noteContainer .show-more')]; a.forEach(e=>e.click()); return a.length})()")
        total += n
        _sleep(0.9)
    return total


def _xhs_scroll_bottom(target: str, rounds: int = 3) -> None:
    for _ in range(rounds):
        _eval(target, "(()=>{const s=document.querySelector('.note-scroller'); if(s){s.scrollTop=s.scrollHeight; s.dispatchEvent(new Event('scroll',{bubbles:true}));} return 'ok'})()")
        _sleep(0.8)


def _xhs_search_cards(target: str, keyword: str, timeout: float = 40.0) -> list[dict[str, Any]]:
    url = "https://www.xiaohongshu.com/search_result?keyword=" + urllib.parse.quote(keyword) + "&source=web_explore_feed"
    _navigate(target, url)
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            state = _eval_json(target, "JSON.stringify({ready:document.readyState,n:document.querySelectorAll('section.note-item').length})")
            if state.get("ready") == "complete" and int(state.get("n") or 0) > 0:
                break
        except Exception:  # noqa: BLE001
            pass
        _sleep(0.7)
    else:
        raise SocialCollectError(f"小红书搜索页没有结果（可能未登录或页面受限）：{keyword}")
    cards = _eval_json(target, XHS_SEARCH_CARDS_JS) or []
    result = []
    for card in cards:
        if not re.fullmatch(r"[0-9a-f]{24}", str(card.get("note_id") or "")):
            continue
        result.append(card)
    return result


def collect_xiaohongshu(
    keyword: str,
    *,
    max_notes: int = 10,
    max_comments: int = 500,
    output_dir: str | Path,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """小红书站内搜索 → 卡片 → 笔记评论 → comments CSV。"""
    keyword = str(keyword or "").strip()
    if not keyword:
        raise SocialCollectError("关键词不能为空。")
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    def report(label: str) -> None:
        if progress:
            try:
                progress(label)
            except Exception:  # noqa: BLE001
                pass

    report(f"正在搜索：小红书「{keyword}」…")
    target = _new_tab("about:blank")
    try:
        cards = _xhs_search_cards(target, keyword)
        cards.sort(key=lambda c: _to_int(c.get("like_text") or c.get("text") or ""), reverse=True)
        selected = cards[: max(1, int(max_notes))]
        notes: list[dict[str, Any]] = []
        comments: list[dict[str, Any]] = []
        seen_comments: set[str] = set()
        for index, card in enumerate(selected, start=1):
            note_id = str(card["note_id"])
            report(f"正在采集：小红书第 {index}/{len(selected)} 篇笔记评论「{note_id[:8]}…」")
            try:
                _navigate(target, str(card.get("href") or ""))
                _xhs_wait_for_note(target, note_id)
                _xhs_expand_replies(target)
                _xhs_scroll_bottom(target)
                data = _eval_json(target, XHS_EXTRACT_JS)
                note = data.get("note") or {}
                note["search_keyword"] = keyword
                note["search_rank"] = index
                notes.append(note)
                for c in data.get("comments") or []:
                    cid = str(c.get("comment_id") or "")
                    if cid and cid in seen_comments:
                        continue
                    if cid:
                        seen_comments.add(cid)
                    row = dict(c)
                    row["search_keyword"] = keyword
                    row["note_id"] = note.get("note_id", "")
                    row["note_url"] = note.get("note_url", "")
                    row["note_title"] = note.get("note_title", "")
                    row["note_like"] = note.get("note_like", 0)
                    row["note_collect"] = note.get("note_collect", 0)
                    row["note_comment"] = note.get("note_comment", 0)
                    comments.append(row)
                    if len(comments) >= int(max_comments):
                        break
                if len(comments) >= int(max_comments):
                    break
            except Exception as exc:  # noqa: BLE001
                notes.append({"note_id": note_id, "note_title": card.get("text", "")[:120], "error": f"{type(exc).__name__}: {exc}"})
        rows = [
            {
                "user_id": c.get("user_id", ""), "nickname": c.get("nickname", ""), "content": c.get("content", ""),
                "comment_time": c.get("comment_time_raw", ""), "source_url": c.get("note_url", ""),
                "ip_location": c.get("ip_location", ""), "original_comment_id": c.get("comment_id", ""),
                "post_title": c.get("note_title", ""), "is_reply": "1" if c.get("is_reply") else "0",
                "likes": c.get("likes", 0), "comment_time_raw": c.get("comment_time_raw", ""),
                "parent_comment_id": c.get("parent_comment_id") or "", "search_keyword": keyword,
                "note_like": c.get("note_like", 0), "note_collect": c.get("note_collect", 0),
                "note_comment": c.get("note_comment", 0),
            }
            for c in comments
        ]
        csv_path = out_dir / "xiaohongshu_comments.csv"
        with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=XHS_COMMENT_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        (out_dir / "notes.json").write_text(json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8")
        summary = {
            "platform": "xiaohongshu", "keyword": keyword,
            "cards_scanned": len(cards), "notes_selected": len(selected),
            "notes_collected": sum(1 for n in notes if not n.get("error")),
            "comment_count": len(rows), "unique_user_count": len({r["user_id"] for r in rows if r.get("user_id")}),
            "csv_path": str(csv_path.resolve()),
            "note_stats": [
                {"note_id": n.get("note_id"), "title": str(n.get("note_title") or "")[:80],
                 "comments": n.get("note_comment", ""), "error": n.get("error")}
                for n in notes
            ],
        }
        (out_dir / "collection_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        return summary
    finally:
        _close_tab(target)


# ---------------------------------------------------------------------------
# 抖音：搜索 → 视频 → 评论 → CSV
# ---------------------------------------------------------------------------

DOUYIN_EXTRACT_JS = "(()=>{\n  const items=[...document.querySelectorAll('[data-e2e=\"comment-item\"]')];\n  const rows=items.map(el=>{\n    const nested=!!(el.parentElement&&el.parentElement.closest('[data-e2e=\"comment-item\"]'));\n    const named=[...el.querySelectorAll('a[href*=\"/user/\"]')].find(a=>(a.innerText||'').trim());\n    const c=el.querySelector('.FduGc_lz'); const tl=el.querySelector('.VAQA49VP');\n    const cid=((el.querySelector('[id^=\"tooltip_\"]')||{}).id||'').replace('tooltip_','');\n    const timeRaw=tl?tl.innerText.trim():''; const parts=timeRaw.split('·');\n    const likesEl=el.querySelector('.a2ls69qS span');\n    return {nested,nickname:named?named.innerText.trim():'',user_key:named?(named.getAttribute('href')||'').split('/user/')[1].split('?')[0]:'',content:c?c.innerText.trim():'',time_raw:parts[0]||'',ip:parts.slice(1).join('·')||'',comment_id:cid,likes:likesEl?likesEl.innerText.trim():''};\n  });\n  const seen=new Set(); const dedupe=rows.filter(r=>{if(!r.comment_id||seen.has(r.comment_id))return false;seen.add(r.comment_id);return true});\n  return JSON.stringify({url:location.href,title:document.title,count:items.length,rows:dedupe});\n})()"

DOUYIN_SCROLL_STATE_JS = r"""JSON.stringify((() => {
  const c = document.querySelector('.route-scroll-container');
  return {n: document.querySelectorAll('[data-e2e="comment-item"]').length, sh: c ? c.scrollHeight : 0, ch: c ? c.clientHeight : 0, st: c ? c.scrollTop : 0};
})())"""

DOUYIN_SCROLL_JS = r"""(() => { const c = document.querySelector('.route-scroll-container'); if (!c) return 'no'; c.scrollTop = c.scrollHeight; c.dispatchEvent(new Event('scroll', {bubbles: true})); return 'ok'; })()"""


def _douyin_search_videos(target: str, keyword: str, timeout: float = 40.0) -> list[dict[str, Any]]:
    url = "https://www.douyin.com/search/" + urllib.parse.quote(keyword) + "?type=video"
    _navigate(target, url)
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            state = _eval_json(target, "JSON.stringify({ready:document.readyState,n:document.querySelectorAll('a[href*=\"/video/\"]').length})")
            if state.get("ready") == "complete" and int(state.get("n") or 0) > 0:
                break
        except Exception:  # noqa: BLE001
            pass
        _sleep(0.8)
    else:
        raise SocialCollectError(f"抖音搜索页没有结果（可能未登录或页面受限）：{keyword}")
    links = _eval_json(target, "JSON.stringify([...document.querySelectorAll('a[href*=\"/video/\"]')].map(a=>a.href))") or []
    videos: list[dict[str, Any]] = []
    seen: set[str] = set()
    for href in links:
        m = re.search(r"/video/(\d+)", str(href))
        if not m or m.group(1) in seen:
            continue
        seen.add(m.group(1))
        videos.append({"video_id": m.group(1), "url": "https://www.douyin.com/video/" + m.group(1)})
    return videos


def _douyin_collect_video(target: str, video: dict[str, Any]) -> dict[str, Any]:
    vid = str(video["video_id"])
    _navigate(target, str(video["url"]))
    deadline = time.time() + 45
    info: dict[str, Any] = {}
    while time.time() < deadline:
        try:
            info = _eval_json(target, "JSON.stringify({u:location.href,t:document.title,rs:document.readyState})")
            if vid in str(info.get("u", "")) and info.get("rs") == "complete":
                break
        except Exception:  # noqa: BLE001
            pass
        _sleep(0.7)
    _sleep(1.2)
    rows: dict[str, dict[str, Any]] = {}

    def take() -> int:
        data = _eval_json(target, DOUYIN_EXTRACT_JS)
        count = 0
        for row in (data or {}).get("rows") or []:
            cid = str(row.get("comment_id") or "")
            if cid and cid not in rows:
                row["video_url"] = video["url"]
                row["video_title"] = data.get("title", "")
                rows[cid] = row
                count += 1
        return count

    take()
    last = int((_eval_json(target, DOUYIN_SCROLL_STATE_JS) or {}).get("n", 0))
    stale = 0
    for _ in range(6):
        _eval(target, DOUYIN_SCROLL_JS)
        _sleep(1.8)
        take()
        state = _eval_json(target, DOUYIN_SCROLL_STATE_JS) or {}
        n = int(state.get("n", 0))
        if n == last:
            stale += 1
            if stale >= 2:
                break
        else:
            stale = 0
        last = n
    return {"video_id": vid, "url": video["url"], "title": info.get("t", ""), "comment_items": last, "rows": list(rows.values())}


def collect_douyin(
    keyword: str,
    *,
    max_videos: int = 10,
    max_comments: int = 500,
    output_dir: str | Path,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """抖音站内搜索 → 视频 → 评论 → comments CSV。"""
    keyword = str(keyword or "").strip()
    if not keyword:
        raise SocialCollectError("关键词不能为空。")
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    def report(label: str) -> None:
        if progress:
            try:
                progress(label)
            except Exception:  # noqa: BLE001
                pass

    report(f"正在搜索：抖音「{keyword}」…")
    target = _new_tab("about:blank")
    try:
        videos = _douyin_search_videos(target, keyword)
        selected = videos[: max(1, int(max_videos))]
        all_rows: list[dict[str, Any]] = []
        meta: list[dict[str, Any]] = []
        seen: set[str] = set()
        for index, video in enumerate(selected, start=1):
            report(f"正在采集：抖音第 {index}/{len(selected)} 条视频评论（{video['video_id']}）")
            try:
                result = _douyin_collect_video(target, video)
                meta.append({"video_id": result["video_id"], "url": result["url"], "title": result["title"], "comment_items": result["comment_items"], "rows": len(result["rows"])})
                for row in result["rows"]:
                    cid = str(row.get("comment_id") or "")
                    if not cid or cid in seen:
                        continue
                    seen.add(cid)
                    all_rows.append(row)
                    if len(all_rows) >= int(max_comments):
                        break
                if len(all_rows) >= int(max_comments):
                    break
            except Exception as exc:  # noqa: BLE001
                meta.append({"video_id": video["video_id"], "url": video["url"], "error": f"{type(exc).__name__}: {exc}"})
        rows = [
            {
                "user_id": r.get("user_key", ""), "nickname": r.get("nickname", ""), "content": r.get("content", ""),
                "comment_time": r.get("time_raw", ""), "source_url": r.get("video_url", ""), "ip_location": r.get("ip", ""),
                "original_comment_id": r.get("comment_id", ""), "video_title": r.get("video_title", ""),
                "is_reply": "1" if r.get("nested") else "0", "likes": r.get("likes", ""), "comment_time_raw": r.get("time_raw", ""),
            }
            for r in all_rows
        ]
        csv_path = out_dir / "douyin_comments.csv"
        with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=DOUYIN_COMMENT_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        (out_dir / "videos.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        summary = {
            "platform": "douyin", "keyword": keyword,
            "videos_found": len(videos), "videos_selected": len(selected),
            "videos_with_comments": sum(1 for m in meta if int(m.get("rows", 0)) > 0),
            "comment_count": len(rows), "unique_user_count": len({r["user_id"] for r in rows if r.get("user_id")}),
            "csv_path": str(csv_path.resolve()), "video_stats": meta,
        }
        (out_dir / "collection_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        return summary
    finally:
        _close_tab(target)


# ---------------------------------------------------------------------------
# 统一入口
# ---------------------------------------------------------------------------


def collect_platform_comments(
    keyword: str,
    platforms: list[str] | None = None,
    *,
    max_items: int = 10,
    max_comments: int = 500,
    output_dir: str | Path | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """按平台批量采集（每个平台一个子目录 + comments CSV）。"""
    keyword = str(keyword or "").strip()
    if not keyword:
        raise SocialCollectError("关键词不能为空。")
    available = check_collector_available()
    if not available.get("available"):
        raise SocialCollectError(str(available.get("message") or "需要登录态/采集服务未启动"))
    plats = normalize_platforms(platforms)
    root = Path(output_dir) if output_dir else Path(os.getcwd()) / "runs" / "social_collect"
    root.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    errors: list[str] = []
    for platform in plats:
        sub = root / platform
        try:
            if platform == "xiaohongshu":
                res = collect_xiaohongshu(keyword, max_notes=max_items, max_comments=max_comments, output_dir=sub, progress=progress)
            else:
                res = collect_douyin(keyword, max_videos=max_items, max_comments=max_comments, output_dir=sub, progress=progress)
            res["output_dir"] = str(sub.resolve())
            results.append(res)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{platform}: {type(exc).__name__}: {exc}")
    summary = {
        "keyword": keyword, "platforms": plats, "collector": available,
        "output_dir": str(root.resolve()), "results": results, "errors": errors,
    }
    (root / "collection_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    if not results:
        raise SocialCollectError("站内采集失败：" + ("；".join(errors) or "无结果"))
    return summary
