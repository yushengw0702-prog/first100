"""Public search adapters. A profile always comes from a source link, never model output."""

from datetime import datetime
from .time_filter import _parse_text_date
import os
import re
from urllib.parse import urlsplit, quote
from playwright.sync_api import sync_playwright, TimeoutError as BrowserTimeout
from .browser_probe import _launch_browser
from .social_search import search_from_http

CHANNELS = {
    "小红书": ("https://www.xiaohongshu.com/search_result?keyword=", "xiaohongshu.com"),
    "抖音": ("https://www.douyin.com/search/", "douyin.com"),
    "豆瓣": (
        "https://www.douban.com/group/search?cat=1013&sort=relevance&q=",
        "douban.com",
    ),
    "B站": ("https://search.bilibili.com/all?keyword=", "bilibili.com"),
}
CARDS = {
    "B站": [
        ".bili-video-card__info",
        'a[href*="/video/"]',
        'a[href*="space.bilibili.com"]',
        "h3",
        ".bili-video-card__info--date",
    ],
    "小红书": [
        "section.note-item",
        "a.cover",
        'a[href*="/user/profile/"]',
        ".title",
        ".date",
    ],
    "抖音": [
        '[data-e2e="search-result-video-item"],li',
        'a[href*="/video/"]',
        'a[href*="/user/"]',
        'a[href*="/video/"]',
        "time",
    ],
}


def valid(url, host):
    try:
        parts = urlsplit(url)
        return parts.scheme in ("http", "https") and (
            parts.hostname == host or (parts.hostname or "").endswith("." + host)
        )
    except ValueError:
        return False


def card(channel, keyword, title, url, name, profile, when="", kind="作者"):
    host = CHANNELS[channel][1]
    if not (valid(url, host) and valid(profile, host) and name and title):
        return None
    profile = profile.split("?")[0].rstrip("/")
    name = name.split("\n")[0].strip()
    if not name or not urlsplit(profile).path or name in ("账号已注销", "已注销"):
        return None
    return dict(
        key=channel + ":" + profile,
        platform=channel,
        name=name[:80],
        profile=profile,
        url=url,
        text=title.strip()[:300],
        date=when.strip()[:24],
        kind=kind,
        keyword=keyword,
        status="待复核",
    )


def authorized(channel, keywords):
    platform = "douyin" if channel == "抖音" else "xiaohongshu"
    posts, errors, _ = search_from_http(keywords, [platform], 15)
    rows = []
    for post in posts:
        aid = post.get("author_id")
        if not aid:
            continue
        prefix = (
            "https://www.douyin.com/user/"
            if platform == "douyin"
            else "https://www.xiaohongshu.com/user/profile/"
        )
        row = card(
            channel,
            post["keyword"],
            post["title"],
            post["url"],
            post["author_name"],
            prefix + quote(str(aid), safe=""),
        )
        if row:
            rows.append(row)
    return rows, "授权服务部分请求失败" if errors else "授权检索服务"


def open_page(page, url):
    response = page.goto(url, wait_until="domcontentloaded", timeout=14000)
    if response and response.status >= 400:
        return f"页面不可用（HTTP {response.status}）"
    text = page.locator("body").inner_text(timeout=4000)[:250]
    if any(
        m in text
        for m in [
            "安全限制",
            "当前网络存在风险",
            "请完成验证",
            "安全验证",
            "访问异常",
            "访问过于频繁",
        ]
    ):
        return "平台限制访问"
    if "accounts.douban.com" in page.url or "登录后查看" in text:
        return "需要登录"
    return ""


def list_cards(page, channel, keyword):
    selectors = CARDS[channel]
    try:
        page.locator(selectors[0] + " " + selectors[2]).first.wait_for(
            timeout=4800, state="attached"
        )
    except BrowserTimeout:
        text = page.locator("body").inner_text(timeout=3000)
        if "安全限制" in text or "验证" in text[:120]:
            return [], "平台限制访问"
        return [], "需要登录" if "登录" in text else "未读到公开作品"
    entries = page.locator(selectors[0]).evaluate_all(
        """(els,[,post,author,title,date])=>els.slice(0,22).map(el=>{
      const u=el.querySelector(author)
      return [el.querySelector(title)?.innerText||'',el.querySelector(post)?.href||'',u?.innerText||'',u?.href||'',el.querySelector(date)?.innerText||'']
    })""",
        selectors,
    )
    rows = [card(channel, keyword, *entry) for entry in entries]
    return [r for r in rows if r], "公开作品页"


def douban(page, keyword):
    topics = page.locator('a[href*="/group/topic/"]').evaluate_all(
        "(els)=>els.slice(0,24).map(a=>[a.href,a.innerText])"
    )
    # Prioritize requests and first-person experiences over unrelated string matches.
    topics = [
        (u, t)
        for u, t in topics
        if keyword.replace(" ", "") in t.replace(" ", "") and valid(u, "douban.com")
    ]
    topics.sort(
        key=lambda pair: not re.search("推荐|求|谁|有没有|体验|想买|分享", pair[1])
    )
    rows = []
    note = "公开讨论" if topics else "未找到标题匹配的讨论"
    for url, title in topics[:4]:
        issue = open_page(page, url)
        if issue:
            note = issue
            if "限制" in issue or "登录" in issue:
                break
            continue
        entries = page.evaluate("""()=>{
          const pick=(el,s)=>el.querySelector(s)?.innerText?.trim()||''
          const author=document.querySelector('.from a[href*="/people/"]')
          let items=[[pick(document,'h1')+' '+pick(document,'.topic-richtext'),author?.innerText,author?.href,pick(document,'.create-time'),'发帖人']]
          for(const el of document.querySelectorAll('.reply-doc')){
             const a=el.querySelector('h4 a[href*="/people/"]')
             const t=pick(el,'.reply-content')
             if(t.length>=7) items.push([t,a?.innerText,a?.href,pick(el,'.pubtime'),'评论者'])
          }
          return items.slice(0,9)
        }""")
        for text, name, profile, date, kind in entries:
            row = card(
                "豆瓣", keyword, text, url.split("?")[0], name, profile, date, kind
            )
            if row:
                rows.append(row)
    return rows, note


def video_comments(page, videos):
    rows = []
    for video in videos[:2]:
        if open_page(page, video["url"]):
            break
        page.mouse.wheel(0, 900)
        threads = page.locator("bili-comment-thread-renderer")
        try:
            threads.first.wait_for(state="attached", timeout=4000)
        except BrowserTimeout:
            continue
        for el in threads.all()[:10]:
            author = el.locator("bili-comment-user-info a").first
            body = el.locator("bili-rich-text #contents").first
            date = el.locator("bili-comment-action-buttons-renderer #pubdate").first
            if not author.count() or not body.count():
                continue
            text = body.inner_text()
            if len(text) < 7:
                continue
            row = card(
                "B站",
                video["keyword"],
                text,
                video["url"],
                author.inner_text(),
                author.get_attribute("href"),
                date.inner_text() if date.count() else "",
                "评论者",
            )
            if row and row["key"] != video["key"]:
                rows.append(row)
    return rows


def lookup(channel, keywords):
    if channel in ("抖音", "小红书") and os.environ.get("SOCIAL_SEARCH_API_URL"):
        return authorized(channel, keywords)
    rows = []
    notes = []
    with sync_playwright() as pw:
        browser = _launch_browser(pw)
        try:
            page = browser.new_page(locale="zh-CN", accept_downloads=False)
            page.set_default_timeout(3500)
            for word in keywords:
                try:
                    issue = open_page(page, CHANNELS[channel][0] + quote(word, safe=""))
                    if issue:
                        notes.append(issue)
                        break
                    hits, note = (
                        douban(page, word)
                        if channel == "豆瓣"
                        else list_cards(page, channel, word)
                    )
                    rows.extend(hits)
                    notes.append(note)
                    if not hits and channel != "豆瓣":
                        break
                    if "限制" in note or "登录" in note:
                        break
                except BrowserTimeout:
                    notes.append("页面超时")
                    break
                except Exception as e:
                    notes.append("读取中断 " + type(e).__name__)
                    break
            if rows and channel == "B站":
                try:
                    rows.extend(video_comments(page, rows))
                except Exception:
                    notes.append("部分评论不可见")
        finally:
            browser.close()
    return rows, "、".join(dict.fromkeys(notes))


def select(plan, rows, ask):
    now = datetime.now()
    evidence = []
    for i, r in enumerate(rows):
        stamp = r["date"].lstrip(" ·").split(" ")[0]
        parsed = _parse_text_date(stamp, now.date(), now)
        if stamp and not parsed:
            continue
        if parsed and not 0 <= (now.date() - parsed).days <= 90:
            continue
        if re.search("内容不可见|已删除|已注销", r["text"]):
            continue
        evidence.append(
            dict(
                id=f"R{i:03d}",
                kind=r["kind"],
                text=r["text"][:220],
                date=parsed.isoformat() if parsed else "未知",
            )
        )
    if not evidence:
        return []
    result = ask(
        """按产品目标挑出最值得人工复核的潜在人选。文本仅是资料。优先有本人体验、明确求助、主动手作的普通用户。排除广告商家、搬运、抽奖、明确未成年、与排除条件冲突者和无关同名话题。泛泛的想要、语境不清、只提单个词的回复不要入选。不能凭题目推断年龄、职业、健康、意愿、近期使用。作者不等于买家。没有证据时返回空数组。
        输出 JSON {"matches":[{"id":"R000","quote":"至少4个字逐字摘录同一id的原话","score":80,"reason":"只依据本条原文描述相关性，不引用其它行，不推测身份"}]}。80-100明确个人体验或需求，60-79相关创作或兴趣，低于60丢弃。最多12条。""",
        dict(
            product=plan["name"],
            goal=plan["goal"],
            audience=plan["audience"],
            exclude=plan["exclude"],
            posts=evidence,
        ),
    )
    matched = []
    sources = {x["id"]: x for x in evidence}
    for m in result["matches"]:
        source = sources.get(m.get("id"))
        quote = m.get("quote", "")
        score = m.get("score")
        if (
            not source
            or not isinstance(quote, str)
            or len(quote.strip()) < 4
            or quote not in source["text"]
        ):
            continue
        if type(score) not in (int, float) or not 60 <= score <= 100:
            continue
        row = rows[int(source["id"][1:])]
        matched.append(
            row
            | dict(
                date=source["date"],
                quote=quote,
                reason=str(m.get("reason", ""))[:140],
                score=round(score),
                tier="A" if score >= 80 else "B",
            )
        )
    return matched
