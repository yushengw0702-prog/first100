"""Only accept public, linked comments. Never ingest a browser profile or cookies."""

import re
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

from .discovery import card
from .time_filter import _parse_text_date

SITES = {"小红书": "https://www.xiaohongshu.com", "抖音": "https://www.douyin.com"}
SKIP = re.compile(
    r"未成年|小学生|初中|高中|中考|我妈|[0-9]{7}|肌无力|adhd|病|抑郁|疼|@|痛|诊断|吃药|焦虑|残疾|症|医院|接单|批发|代购|旗舰店|厂家|工厂|引流|私信我|代理商|微信|已注销",
    re.IGNORECASE,
)


def canonical(platform, url):
    site = SITES[platform]
    parts = urlsplit(url)
    if parts.scheme != "https" or "https://" + parts.netloc != site:
        raise ValueError
    if platform == "小红书":
        match = re.fullmatch(
            r"/(?:explore|search_result)/([a-fA-F0-9]{24})/?", parts.path
        )
        if match:
            return site + "/explore/" + match[1]
    else:
        if re.fullmatch(r"/(?:video|note)/\d{12,24}", parts.path):
            return site + parts.path
        mid = parse_qs(parts.query).get("modal_id", [""])[0]
        if parts.path.startswith("/search/") and re.fullmatch(r"\d{12,24}", mid):
            return site + "/video/" + mid
    raise ValueError("invalid source")


def normalize(posts, now=None, *, fast=False):
    now = now or datetime.now()
    if not isinstance(posts, list) or not 1 <= len(posts) <= 40:
        raise ValueError
    by_site, rows, links, seen = {}, [], set(), set()
    for p in posts:
        platform = p["platform"]
        url = canonical(platform, p["url"])
        if url in links:
            continue
        links.add(url)
        comments = p["comments"]
        if not isinstance(comments, list) or len(comments) > 300:
            raise ValueError
        s = by_site.setdefault(
            platform, {"posts": 0, "seen": 0, "valid": 0, "matched": 0}
        )
        s["posts"] += 1
        s["seen"] += min(300, max(len(comments), int(p.get("seen", 0))))
        for c in comments:
            path = c["profile"]
            pattern = (
                r"/user/profile/[A-Fa-f0-9]{24}"
                if platform == "小红书"
                else r"/user/[A-Za-z0-9_-]{10,160}"
            )
            if c.get("author") or not re.fullmatch(pattern, path):
                continue
            text = c["text"].strip().removesuffix("\n作者赞过").strip()[:300]
            name = c["name"].strip()[:80]
            stamp = c["date"].strip()[:24]
            if (
                len(text) < (2 if fast else 4)
                or SKIP.search(name + text)
                or (fast and not re.search(r"[一-鿿A-Za-z]", text))
            ):
                continue
            if re.fullmatch(r"[12]个?月前", stamp):
                # Coarse buckets are evidence of recency, never a precise date.
                label = stamp
            else:
                if not re.fullmatch(
                    r"(?:(?:\d{4}[-年])?\d{1,2}[-月]\d{1,2}日?|今天|刚刚|昨天|前天|\d{1,3}(?:秒|分钟|小时|天|周)前)(?: \d{1,2}:\d{2})?",
                    stamp,
                ):
                    continue
                date = _parse_text_date(stamp, now.date(), now)
                if not date or not 0 <= (now.date() - date).days <= 90:
                    continue
                label = stamp if stamp.endswith("周前") else date.isoformat()
            r = card(
                platform,
                p["keyword"].strip()[:40],
                text,
                url,
                name,
                SITES[platform] + path,
                label,
                "评论者",
            )
            if not r or (r["key"], text) in seen:
                continue
            seen.add((r["key"], text))
            rows.append(
                r
                | {"post": p["title"].strip()[:120], "captured": now.date().isoformat()}
            )
            s["valid"] += 1
    if len(rows) > 1200:
        raise ValueError
    return {
        "rows": rows,
        "channels": by_site,
        "keywords": list(dict.fromkeys(p["keyword"][:40] for p in posts)),
        "accounts": len({r["key"] for r in rows}),
        "at": now.strftime("%Y-%m-%d %H:%M"),
    }


def specific_experience(text):
    """Reject short ownership/price claims even when the model rates them highly."""
    if len(text) < 8 or re.search(
        r"小卖铺|我要买|想买一个|只想买|求链接|还没买|没玩过", text
    ):
        return False
    speaker = re.search(r"我|本人|自己|手上有|入手了|刚到|昨天到手|[玩盘用做]了", text)
    detail = re.search(
        r"定制|制作|自己做|自己搭|玩了|玩坏|玩过|盘了|盘起|盘太|捏[了着]|换着捏|用过|用了|使用|体验|手感|阻力|卡手|丝滑|磨砂|裂[缝了开]|断了|按[键压了]|敲[了击]|声音|质感|试过|试了|对比|最喜欢|第一次玩|打磨|组装|设计了|尝试|做了|搭配了|操作|每天|每次|一周|小时|反馈|功能|习惯|效率|流程|解决|成本|耗时|效果|卡顿|报错|安装|调试|部署|教程",
        text,
    )
    return bool(speaker and detail)


def judge(plan, rows, ask):
    # Only the anonymized text and context go to the model.
    evidence = {
        f"C{i}": {"comment": r["text"], "topic": r["post"]}
        for i, r in enumerate(rows)
        if specific_experience(r["text"])
        or (
            len(r["text"]) >= 12
            and re.search(r"我|本人|自己|亲测|入手|用了|测过|实测", r["text"])
            and not re.search(r"想买|打算买|没用过|没玩过|小卖铺", r["text"])
        )
    }
    if not evidence:
        return
    result = ask(
        """严格筛选有直接证据的目标用户。topic 是别人的作品，只能解释语境，不可作为评论者经历；只能根据 comment 本人的原话判断。仅纳入本人明确有相关产品使用、把玩、制作或定制经历，并有具体细节的普通用户。排除求购、同款打卡、想买、单纯评价视频、只求链接、送人、商家、疑似未成年、与排除项冲突、涉及健康或联系信息。不得猜测年龄职业、是否同意参与、具体使用日期。仅凭同款、价格、购买渠道、预测、建议和含糊的对比不能入选。若涉及定制，明确自述批量定制属于具体经历。与产品核心场景直接相关且有使用细节 95-100，相关品类有具体把玩细节 85-94，弱证据一律不返回。只输出 JSON {"matches":[{"id":"C0","score":91,"quote":"逐字摘自本条comment的至少四字原话","reason":"简短说明可核验的经历和对本次测试的价值"}]}，允许空数组。""",
        {
            "product": plan["name"],
            "goal": plan["goal"],
            "audience": plan["audience"],
            "exclude": plan["exclude"],
            "evidence": evidence,
        },
    )
    for m in result["matches"]:
        key = m.get("id")
        if key not in evidence:
            continue
        r = rows[int(key[1:])]
        q = m.get("quote")
        score = m.get("score")
        if (
            isinstance(q, str)
            and len(q.strip()) >= 4
            and q in r["text"]
            and type(score) in (int, float)
            and 85 <= score <= 100
        ):
            yield r | {
                "quote": q,
                "reason": str(m.get("reason", ""))[:150],
                "tier": "A",
                "score": round(score),
            }


def collect(uid, d, job, get, update, ask):
    current = job["batch"].copy()
    rows = current.pop("rows")
    if get(uid)["status"] != "active":
        update(uid, "任务已暂停，未写入评论。")
        return
    update(
        uid,
        f"浏览器回传 {sum(c['seen'] for c in current['channels'].values())} 条评论，去重与时间过滤后 {len(rows)} 条，涉及 {current['accounts']} 个平台账号。",
    )
    found = {}
    leads = {r["key"]: r for r in d["leads"]}
    for start in range(0, len(rows), 32):
        if get(uid)["status"] != "active":
            update(uid, "任务已暂停，本轮筛选停止。")
            return
        group = rows[start : start + 32]
        for r in judge(d["plan"], group, ask):
            k = r["key"]
            if leads.get(k, {}).get("status") == "拒绝联系":
                continue
            if k not in found or found[k]["score"] < r["score"]:
                found[k] = r
        update(
            uid,
            f"评论复核 {start + len(group)} / {len(rows)} · {len(found)} 个账号有可核对的经历原话",
        )
    if get(uid)["status"] != "active":
        return
    shortlist = sorted(found.values(), key=lambda r: -r["score"])[: d["plan"]["count"]]
    keys = [r["key"] for r in shortlist]
    previous = d.get("capture")
    if (
        previous
        and previous["keywords"] == current["keywords"]
        and previous["accounts"] == current["accounts"]
        and previous["at"][:10] == current["at"][:10]
    ):
        # Re-screening the same input replaces only its unreviewed suggestions.
        source_pairs = {(r["key"], r["url"]) for r in rows}
        archived = []
        for k in previous["keys"]:
            old = leads.get(k)
            if (
                old
                and k not in keys
                and old["status"] == "待复核"
                and (k, old["url"]) in source_pairs
            ):
                archived.append(leads.pop(k))
        previous = {**previous, "superseded": archived}
    added = 0
    for r in shortlist:
        k = r["key"]
        current["channels"][r["platform"]]["matched"] += 1
        if k in leads:
            r["status"] = leads[k]["status"]
            if "eligibility" in leads[k]:
                r["eligibility"] = leads[k]["eligibility"]
        else:
            added += 1
        leads[k] = r
    current.update(keys=keys, matched=len(found), new=added)
    history = d.get("capture_history", []) + ([previous] if previous else [])
    update(
        uid,
        f"本轮优先复核 {len(keys)} 个账号，新增 {added} 个。公开评论只能证明相关经历，仍需本人确认入组条件。没有发送邀请。",
        "agent",
        capture=current,
        capture_history=history[-10:],
        leads=shortlist + [v for k, v in leads.items() if k not in keys],
    )
