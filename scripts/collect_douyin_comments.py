"""抖音视频评论采集（关键词选视频 -> 评论采集 -> 筛选可用 CSV）。

依据 docs/douyin-workflow.md（2026-12-19 实测）固化：
- 评论条目：[data-e2e="comment-item"]；comment_id 取 [id^="tooltip_"]；
  正文 .FduGc_lz；昵称/主页 a[href*="/user/"]（user_key = sec_uid，不是数字 uid）；
  时间+IP 在 .VAQA49VP 按“·”分隔；点赞 .a2ls69qS span。
- 评论区是虚拟列表，滚动会卸载旧 DOM：每轮按 comment_id 累积去重，
  最多滚动 6 轮，连续 2 轮数量不涨即停（大帖子也只采得到 DOM 渲染到的部分，
  页面显示总数与实采数要分开记录）。

前置：已登录抖音的浏览器会话。两种接法（传其一）：
  --cdp-url http://localhost:9222        连接已开调试端口的 Edge/Chrome
  --user-data-dir runs/douyin-profile   用持久化目录启动 Edge（msedge channel）
                                          或 Chromium，首次需在窗口里手动登录。

输出（默认前缀 data/douyin_comments）：
  <prefix>_raw_comments.jsonl   原始字段（与 SOP 一致）+ video_url/video_title
  <prefix>_comments.csv         opc_agent screen 可直接读取的列
  <prefix>_videos.json          每个视频的采集数（含 0 评论的视频）

本脚本只读公开评论页，不发评论、不私信、不绕过登录/验证码。
采集到的评论含个人信息，请按平台条款与适用法律保存处理。
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

CSV_FIELDS = [
    "user_id",
    "nickname",
    "content",
    "comment_time",
    "source_url",
    "ip_location",
    "original_comment_id",
    "video_title",
    "is_reply",
    "likes",
    "comment_time_raw",
]

_VIDEO_RE = re.compile(r"/video/(\d+)")
_REL_DAYS_RE = re.compile(r"^(\d+)天前$")
_REL_WEEKS_RE = re.compile(r"^(\d+)周前$")
_REL_HOURS_RE = re.compile(r"^(\d+)小时前$")
_REL_MINUTES_RE = re.compile(r"^(\d+)分钟前$")
_MD_RE = re.compile(r"^(\d{1,2})-(\d{1,2})$")


def video_id_from_url(url: str) -> str | None:
    match = _VIDEO_RE.search(str(url or ""))
    return match.group(1) if match else None


def canonical_video_url(video_id: str) -> str:
    return f"https://www.douyin.com/video/{video_id}"


def sec_uid_from_href(href: str) -> str:
    text = str(href or "")
    if "/user/" not in text:
        return ""
    tail = text.split("/user/", 1)[1]
    tail = tail.split("?", 1)[0].split("#", 1)[0].split("/", 1)[0]
    return unquote(tail)


def split_time_ip(raw: str) -> tuple[str, str]:
    text = str(raw or "").strip()
    for sep in ("·", "•", "|"):
        if sep in text:
            left, right = text.split(sep, 1)
            return left.strip(), right.strip()
    return text, ""


def parse_likes(text: str) -> int:
    value = str(text or "").strip().replace(",", "")
    if not value or value in {"赞", "点赞"}:
        return 0
    if value.endswith("万"):
        try:
            return int(round(float(value[:-1]) * 10000))
        except ValueError:
            return 0
    try:
        return int(float(value))
    except ValueError:
        return 0


def relative_to_absolute(raw: str, today: date) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", text):
        return text[:10]
    md = _MD_RE.match(text)
    if md:
        month, day = int(md.group(1)), int(md.group(2))
        candidate = date(today.year, month, day)
        if candidate > today:
            candidate = date(today.year - 1, month, day)
        return candidate.isoformat()
    if text.startswith("刚刚") or text.startswith("今天"):
        return today.isoformat()
    if text.startswith("昨天"):
        return (today - timedelta(days=1)).isoformat()
    if text.startswith("前天"):
        return (today - timedelta(days=2)).isoformat()
    match = _REL_DAYS_RE.match(text)
    if match:
        return (today - timedelta(days=int(match.group(1)))).isoformat()
    match = _REL_WEEKS_RE.match(text)
    if match:
        return (today - timedelta(weeks=int(match.group(1)))).isoformat()
    if _REL_HOURS_RE.match(text) or _REL_MINUTES_RE.match(text):
        return today.isoformat()
    return text


def normalize_comment(
    raw: dict,
    video_url: str,
    video_title: str = "",
    today: date | None = None,
) -> dict:
    """把一条页面原始评论转换成 screen 可读的 CSV 行（字段口径见 SOP 第 4 步）。"""
    base_date = today or date.today()
    time_raw, ip = split_time_ip(str(raw.get("time_ip") or raw.get("time_raw") or ""))
    if "time_raw" in raw and "ip" in raw:
        time_raw = str(raw.get("time_raw") or "").strip()
        ip = str(raw.get("ip") or "").strip()
    user_key = str(raw.get("user_key") or "").strip()
    if not user_key:
        user_key = sec_uid_from_href(str(raw.get("user_href") or ""))
    likes_raw = raw.get("likes")
    likes = likes_raw if isinstance(likes_raw, int) else parse_likes(str(likes_raw or raw.get("likes_text") or ""))
    return {
        "user_id": user_key,
        "nickname": str(raw.get("nickname") or "").strip(),
        "content": str(raw.get("content") or "").strip(),
        "comment_time": relative_to_absolute(time_raw, base_date),
        "source_url": video_url,
        "ip_location": ip or "未知",
        "original_comment_id": str(raw.get("comment_id") or "").strip(),
        "video_title": video_title,
        "is_reply": "1" if raw.get("nested") else "0",
        "likes": likes,
        "comment_time_raw": time_raw,
    }


def dedupe_comments(raw_items: list[dict]) -> list[dict]:
    seen: set[str] = set()
    out: list[dict] = []
    for item in raw_items:
        cid = str(item.get("comment_id") or "").strip()
        if cid:
            if cid in seen:
                continue
            seen.add(cid)
        out.append(item)
    return out


EXTRACT_COMMENTS_JS = """
() => {
  const items = Array.from(document.querySelectorAll('[data-e2e="comment-item"]'));
  return items.map((el) => {
    const tooltip = el.querySelector('[id^="tooltip_"]');
    const commentId = tooltip ? tooltip.id.replace('tooltip_', '') : '';
    const contentEl = el.querySelector('.FduGc_lz');
    const content = contentEl ? contentEl.innerText.trim() : '';
    const links = Array.from(el.querySelectorAll('a[href*="/user/"]'));
    const userLink = links.find((a) => a.innerText && a.innerText.trim()) || links[0] || null;
    const nickname = userLink ? userLink.innerText.trim() : '';
    const userHref = userLink ? userLink.href : '';
    const timeEl = el.querySelector('.VAQA49VP');
    const timeIp = timeEl ? timeEl.innerText.trim() : '';
    const likeEl = el.querySelector('.a2ls69qS span');
    const likesText = likeEl ? likeEl.innerText.trim() : '';
    const nested = !!(el.parentElement && el.parentElement.closest('[data-e2e="comment-item"]') !== null);
    return {
      comment_id: commentId,
      content: content,
      nickname: nickname,
      user_href: userHref,
      time_ip: timeIp,
      likes_text: likesText,
      nested: nested,
    };
  });
}
"""

VIDEO_TITLE_JS = """
() => {
  const og = document.querySelector('第三方[property="og:title"]');
  if (og && og.getAttribute('content')) return og.getAttribute('content').trim();
  const h1 = document.querySelector('h1');
  if (h1 && h1.innerText.trim()) return h1.innerText.trim();
  return (document.title || '').replace(/\\s*-\\s*抖音.*$/, '').trim();
}
"""

SEARCH_LINKS_JS = """
() => {
  const hrefs = Array.from(document.querySelectorAll('a[href*="/video/"]'))
    .map((a) => a.href)
    .filter(Boolean);
  return hrefs;
}
"""

SCROLL_COMMENTS_JS = """
() => {
  const box = document.querySelector('.route-scroll-container');
  if (box) {
    box.scrollTop = box.scrollHeight;
    box.dispatchEvent(new Event('scroll', {bubbles: true}));
    return true;
  }
  window.scrollTo(0, document.body.scrollHeight);
  return false;
}
"""


def _wait_ready(page, extra_seconds: float = 1.2) -> None:
    try:
        page.wait_for_load_state("complete", timeout=30000)
    except Exception:
        pass
    time.sleep(extra_seconds)


def collect_video(page, url: str, max_scroll_rounds: int = 6, wait_seconds: float = 1.8) -> tuple[str, list[dict]]:
    page.goto(url, wait_until="domcontentloaded", timeout=90000)
    _wait_ready(page)
    try:
        title = str(page.evaluate(VIDEO_TITLE_JS) or "").strip()
    except Exception:
        title = ""
    seen: dict[str, dict] = {}
    stagnant = 0
    for _round in range(max_scroll_rounds + 1):
        try:
            items = page.evaluate(EXTRACT_COMMENTS_JS) or []
        except Exception:
            items = []
        before = len(seen)
        for item in items:
            cid = str(item.get("comment_id") or "").strip()
            if cid and cid not in seen:
                seen[cid] = item
            elif not cid:
                seen[f"__nokey_{len(seen)}"] = item
        if len(seen) == before:
            stagnant += 1
        else:
            stagnant = 0
        if stagnant >= 2:
            break
        try:
            page.evaluate(SCROLL_COMMENTS_JS)
        except Exception:
            pass
        time.sleep(wait_seconds)
    return title, list(seen.values())


def find_videos_by_keyword(page, keyword: str, max_videos: int = 10, scroll_rounds: int = 4) -> list[str]:
    search_url = f"https://www.douyin.com/search/{quote(keyword)}?type=video"
    page.goto(search_url, wait_until="domcontentloaded", timeout=90000)
    _wait_ready(page, extra_seconds=2.0)
    found: list[str] = []
    seen_ids: set[str] = set()
    for _round in range(scroll_rounds + 1):
        try:
            hrefs = page.evaluate(SEARCH_LINKS_JS) or []
        except Exception:
            hrefs = []
        for href in hrefs:
            vid = video_id_from_url(str(href))
            if vid and vid not in seen_ids:
                seen_ids.add(vid)
                found.append(canonical_video_url(vid))
        if len(found) >= max_videos:
            break
        try:
            page.evaluate(SCROLL_COMMENTS_JS)
        except Exception:
            pass
        time.sleep(1.5)
    return found[:max_videos]


def _open_page(args):
    """返回 (context, page, closer)。Playwright 仅在此处懒加载。"""
    from playwright.sync_api import sync_playwright

    playwright = sync_playwright().start()
    closer_ref: dict[str, object] = {"playwright": playwright, "browser": None}

    def close_all() -> None:
        try:
            browser = closer_ref.get("browser")
            if browser is not None:
                browser.close()
        except Exception:
            pass
        try:
            playwright.stop()
        except Exception:
            pass

    if args.cdp_url:
        browser = playwright.chromium.connect_over_cdp(args.cdp_url)
        closer_ref["browser"] = browser
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        return context, context.new_page(), close_all

    user_data_dir = str(Path(args.user_data_dir))
    last_error: Exception | None = None
    for channel in ("msedge", None):
        try:
            context = playwright.chromium.launch_persistent_context(
                user_data_dir,
                headless=args.headless,
                channel=channel,
                executable_path=args.executable_path or None,
                args=["--disable-blink-features=AutomationControlled"],
            )
            closer_ref["browser"] = context
            return context, context.new_page(), close_all
        except Exception as exc:  # 本机无 Edge 时回退 Chromium
            last_error = exc
            continue
    raise RuntimeError(
        "无法启动浏览器（Edge/Chromium 均失败）。"
        f"请改用 --cdp-url 连接已登录的浏览器，或检查 --executable-path。原始错误：{last_error}"
    )


def build_rows(raw_by_video: list[tuple[str, str, list[dict]]], today: date) -> tuple[list[dict], list[dict]]:
    rows: list[dict] = []
    manifest: list[dict] = []
    for video_url, video_title, items in raw_by_video:
        deduped = dedupe_comments(items)
        manifest.append(
            {
                "video_id": video_id_from_url(video_url) or "",
                "video_url": video_url,
                "video_title": video_title,
                "comment_count": len(deduped),
            }
        )
        for item in deduped:
            rows.append(normalize_comment(item, video_url, video_title, today=today))
    return rows, manifest


def write_outputs(prefix: Path, raw_by_video: list[tuple[str, str, list[dict]]], today: date) -> tuple[Path, Path, Path]:
    prefix.parent.mkdir(parents=True, exist_ok=True)
    raw_path = Path(f"{prefix}_raw_comments.jsonl")
    csv_path = Path(f"{prefix}_comments.csv")
    manifest_path = Path(f"{prefix}_videos.json")

    with raw_path.open("w", encoding="utf-8") as handle:
        for video_url, video_title, items in raw_by_video:
            for item in dedupe_comments(items):
                record = {
                    "nested": bool(item.get("nested")),
                    "nickname": item.get("nickname", ""),
                    "user_key": sec_uid_from_href(str(item.get("user_href") or "")) or str(item.get("user_key") or ""),
                    "content": item.get("content", ""),
                    "time_ip": item.get("time_ip", ""),
                    "comment_id": item.get("comment_id", ""),
                    "likes_text": item.get("likes_text", ""),
                    "video_url": video_url,
                    "video_title": video_title,
                }
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    rows, manifest = build_rows(raw_by_video, today)
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return raw_path, csv_path, manifest_path


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="抖音视频评论采集（登录态浏览器，只读公开评论）")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--keyword", help="关键词：先站内搜索选视频，再逐个采评论")
    group.add_argument("--video-urls", help="逗号分隔的视频链接或视频 ID 列表")
    group.add_argument("--video-urls-file", help="链接清单文件（每行一个链接或 ID）")
    parser.add_argument("--max-videos", type=int, default=10, help="关键词模式最多采几个视频（默认 10）")
    parser.add_argument("--scroll-rounds", type=int, default=6, help="每条视频最多滚动轮次（默认 6）")
    parser.add_argument("--wait-seconds", type=float, default=1.8, help="每轮滚动等待秒数（默认 1.8）")
    parser.add_argument("--today", help="相对时间换算基准日 YYYY-MM-DD（默认今天）")
    parser.add_argument("--out-prefix", default="data/douyin_comments", help="输出前缀（默认 data/douyin_comments）")
    parser.add_argument("--cdp-url", help="连接已开调试端口的浏览器，如 http://localhost:9222")
    parser.add_argument("--user-data-dir", default="runs/douyin-profile", help="持久化浏览器目录（默认 runs/douyin-profile）")
    parser.add_argument("--executable-path", default="", help="Edge/Chrome 可执行文件路径（留空自动探测）")
    parser.add_argument("--headless", action="store_true", help="无头模式（需已登录会话仍可用，一般不加）")
    return parser.parse_args(argv)


def _urls_from_args(args) -> list[str]:
    if args.video_urls:
        raw_items = [part.strip() for part in str(args.video_urls).split(",")]
    elif args.video_urls_file:
        text = Path(args.video_urls_file).read_text(encoding="utf-8")
        raw_items = [line.strip() for line in text.splitlines() if line.strip()]
    else:
        return []
    urls: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        vid = video_id_from_url(item)
        if not vid and item.isdigit():
            vid = item
        url = canonical_video_url(vid) if vid else item
        if url and url not in seen:
            seen.add(url)
            urls.append(url)
    return urls


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    today = date.fromisoformat(args.today) if args.today else date.today()
    context, page, closer = _open_page(args)
    raw_by_video: list[tuple[str, str, list[dict]]] = []
    try:
        if args.keyword:
            urls = find_videos_by_keyword(page, args.keyword, max_videos=max(1, args.max_videos))
            print(f"[collect] 关键词「{args.keyword}」选出 {len(urls)} 条视频")
        else:
            urls = _urls_from_args(args)
            print(f"[collect] 指定 {len(urls)} 条视频")
        if not urls:
            print("没有可采集的视频链接（关键词模式搜索结果为空时请确认已登录抖音）。", file=sys.stderr)
            return 2
        for index, url in enumerate(urls, start=1):
            title, items = collect_video(
                page, url, max_scroll_rounds=max(0, args.scroll_rounds), wait_seconds=max(0.2, args.wait_seconds)
            )
            print(f"[collect] {index}/{len(urls)} {url} 标题={title!r} 评论={len(dedupe_comments(items))}")
            raw_by_video.append((url, title, items))
    finally:
        closer()

    prefix = Path(args.out_prefix)
    raw_path, csv_path, manifest_path = write_outputs(prefix, raw_by_video, today)
    total = sum(len(dedupe_comments(items)) for _u, _t, items in raw_by_video)
    print(f"[collect] 共 {len(raw_by_video)} 条视频、{total} 条评论")
    print(f"[collect] 原始：{raw_path}")
    print(f"[collect] CSV（可直接筛选）：{csv_path}")
    print(f"[collect] 视频清单：{manifest_path}")
    print("[collect] 下一步：python -m opc_agent screen --input <上面的CSV> --out runs/<run> --today <日期> --mode llm")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
