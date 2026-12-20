from __future__ import annotations

import csv
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from openai import OpenAI
from pydantic import BaseModel, Field

from .social_search import (
    ALLOWED_PLATFORM_DOMAINS,
    PLATFORM_LABELS,
    SocialSearchError,
    _call_web_search_structured,
    _has_web_search_evidence,
    _text,
    normalize_keywords,
    normalize_platforms,
    run_social_search,
)


class SocialUsersError(RuntimeError):
    pass


class WebUserItem(BaseModel):
    nickname: str = ""
    user_id: str = ""
    profile_url: str = ""
    bio: str = ""
    followers: str = ""
    likes: str = ""
    related_post_url: str = ""
    matched_keywords: list[str] = Field(default_factory=list)
    matched_reason: str = ""


class WebUserBatch(BaseModel):
    users: list[WebUserItem] = Field(default_factory=list)


USER_CSV_FIELDS = [
    ("platform", "平台代码"),
    ("platform_label", "平台"),
    ("nickname", "用户昵称"),
    ("user_id", "用户ID"),
    ("profile_url", "主页链接"),
    ("bio", "简介"),
    ("followers", "粉丝数"),
    ("likes", "获赞数"),
    ("matched_keywords", "匹配关键词"),
    ("sample_post_titles", "相关作品标题"),
    ("sample_post_urls", "相关作品链接"),
    ("related_post_url", "主页搜索结果关联作品"),
    ("matched_reason", "匹配原因"),
    ("source", "来源"),
    ("needs_verification", "需要人工核验"),
]

UNCERTAIN_NAME_MARKERS = (
    "未能",
    "未找到",
    "未知",
    "无法确认",
    "无法核验",
    "公开搜索",
    "未公开",
    "none",
    "unknown",
    "n/a",
)

UNCERTAIN_REASON_MARKERS = (
    "未能确认",
    "无法确认",
    "不能确认",
    "未能核验",
    "无法核验",
    "无法判断",
    "不能判断",
    "未能证明",
    "仅保留",
    "为保持谨慎",
    "无法仅凭",
)


def _clean(value: Any, limit: int = 300) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit].strip()


def _is_user_profile_url(platform: str, url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").lower()
    if not any(
        host == domain or host.endswith("." + domain)
        for domain in ALLOWED_PLATFORM_DOMAINS.get(platform, ())
    ):
        return False
    path = (parsed.path or "").lower()
    if platform == "douyin":
        if host.endswith("douyin.com") and path.startswith("/user/"):
            return True
        if host.endswith("iesdouyin.com") and path.startswith("/share/user/"):
            return True
        return False
    if platform == "xiaohongshu":
        return host.endswith("xiaohongshu.com") and path.startswith("/user/profile/")
    return False


def _name_is_usable(name: str) -> bool:
    lowered = name.strip().lower()
    if not lowered:
        return False
    return not any(marker in lowered for marker in UNCERTAIN_NAME_MARKERS)


def _match_keywords(declared: list[str], keywords: list[str], reason: str = "") -> list[str]:
    result: list[str] = []
    lowered = {keyword.lower(): keyword for keyword in keywords}
    for item in declared or []:
        key = _text(item).lower()
        if key in lowered and lowered[key] not in result:
            result.append(lowered[key])
        else:
            for raw, original in lowered.items():
                if raw and raw in key and original not in result:
                    result.append(original)
    if not result:
        reason_lower = reason.lower()
        for raw, original in lowered.items():
            if raw and raw in reason_lower:
                result.append(original)
    return result


def _profile_search_from_web(
    keywords: list[str],
    platforms: list[str],
    limit_per_platform: int,
    *,
    api_key: str | None,
    model: str | None,
    base_url: str | None = None,
    timeout: float = 120.0,
    client: Any | None = None,
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    if client is None:
        if not api_key or not model:
            raise SocialUsersError("联网补全用户主页需要 API Key 和模型。")
        client = OpenAI(
            api_key=api_key,
            base_url=base_url or None,
            timeout=timeout,
            max_retries=2,
        )
    users: list[dict[str, Any]] = []
    errors: list[str] = []
    providers: list[str] = []
    for platform in platforms:
        label = PLATFORM_LABELS.get(platform, platform)
        domain = ALLOWED_PLATFORM_DOMAINS.get(platform, (platform,))[0]
        if platform == "douyin":
            profile_hint = "https://www.douyin.com/user/... 形式的用户主页"
        else:
            profile_hint = "https://www.xiaohongshu.com/user/profile/... 形式的用户主页"
        prompt = (
            f"请使用联网搜索，查找{label}上与以下关键词相关的公开创作者/用户主页："
            + "、".join(f"「{keyword}」" for keyword in keywords)
            + f"，最多 {limit_per_platform} 个用户。"
            f"只返回 {domain} 域名、{profile_hint}；不要返回普通作品页、聚合页或登录页。"
            "每条返回 nickname、user_id、profile_url、bio、followers、likes、related_post_url、"
            "matched_keywords、matched_reason。matched_keywords 只能从给定关键词中选择；"
            "看不到的字段留空，不要编造；只有能明确判断该用户内容与关键词相关时才返回，"
            "模糊关联或无法确认时不要返回，也不要猜测。"
        )
        parsed, response, call_errors = _call_web_search_structured(
            client,
            model=str(model or ""),
            prompt=prompt,
            schema=WebUserBatch,
            max_output_tokens=5000,
        )
        if parsed is None:
            detail = "；".join(call_errors[-2:]) if call_errors else "没有返回可解析结果"
            errors.append(f"{platform} 用户主页搜索解析失败：{detail}")
            continue
        if response is None or not _has_web_search_evidence(response):
            errors.append(f"{platform} 未执行联网搜索，用户主页结果已丢弃。")
            continue
        providers.append("openai_web_search")
        count = 0
        for item in parsed.users:
            nickname = _clean(item.nickname, 60)
            profile_url = _clean(item.profile_url, 500)
            if not _name_is_usable(nickname) or not _is_user_profile_url(platform, profile_url):
                continue
            matched = _match_keywords(
                list(item.matched_keywords or []), keywords, _clean(item.matched_reason, 300)
            )
            if not matched:
                continue
            reason = _clean(item.matched_reason, 300)
            if any(marker in reason for marker in UNCERTAIN_REASON_MARKERS):
                continue
            users.append(
                {
                    "platform": platform,
                    "platform_label": label,
                    "nickname": nickname,
                    "user_id": _clean(item.user_id, 100),
                    "profile_url": profile_url,
                    "bio": _clean(item.bio, 300),
                    "followers": _clean(item.followers, 60),
                    "likes": _clean(item.likes, 60),
                    "related_post_url": _clean(item.related_post_url, 500),
                    "matched_keywords": matched,
                    "matched_reason": reason,
                    "source": "profile_web_search",
                    "needs_verification": True,
                }
            )
            count += 1
            if count >= limit_per_platform:
                break
        if count == 0:
            errors.append(f"{platform} 用户主页搜索没有返回可通过域名与关键词核验的公开用户。")
    return users, errors, providers


def _merge_user(target: dict[str, Any], incoming: dict[str, Any]) -> None:
    for key in ("user_id", "profile_url", "bio", "followers", "likes", "related_post_url", "matched_reason"):
        if not target.get(key) and incoming.get(key):
            target[key] = incoming[key]
    keywords = list(target.get("matched_keywords") or [])
    for keyword in incoming.get("matched_keywords") or []:
        if keyword not in keywords:
            keywords.append(keyword)
    target["matched_keywords"] = keywords
    source = set(filter(None, str(target.get("source") or "").split("+")))
    for item in str(incoming.get("source") or "").split("+"):
        if item:
            source.add(item)
    target["source"] = "+".join(sorted(source))
    target["needs_verification"] = True


def _user_from_post(row: dict[str, Any]) -> dict[str, Any] | None:
    nickname = _clean(row.get("author_name"), 60)
    user_id = _clean(row.get("author_id"), 100)
    if not nickname and not user_id:
        return None
    if nickname and not _name_is_usable(nickname):
        nickname = ""
    if not nickname and not user_id:
        return None
    platform = row.get("platform", "")
    return {
        "platform": platform,
        "platform_label": PLATFORM_LABELS.get(platform, platform),
        "nickname": nickname or f"用户 {user_id[:8]}",
        "user_id": user_id,
        "profile_url": "",
        "bio": "",
        "followers": "",
        "likes": "",
        "matched_keywords": [row.get("keyword")] if row.get("keyword") else [],
        "sample_posts": [
            {
                "title": _clean(row.get("title"), 160),
                "url": _clean(row.get("url"), 500),
                "summary": _clean(row.get("description"), 260),
                "keyword": row.get("keyword", ""),
                "likes": row.get("likes", ""),
                "comments": row.get("comments", ""),
            }
        ],
        "related_post_url": "",
        "matched_reason": "",
        "source": "post_search",
        "needs_verification": True,
    }


def _merge_post(target: dict[str, Any], row: dict[str, Any]) -> None:
    posts = target.setdefault("sample_posts", [])
    url = _clean(row.get("url"), 500)
    exists = any(post.get("url") == url and url for post in posts)
    if not exists and len(posts) < 5:
        posts.append(
            {
                "title": _clean(row.get("title"), 160),
                "url": url,
                "summary": _clean(row.get("description"), 260),
                "keyword": row.get("keyword", ""),
                "likes": row.get("likes", ""),
                "comments": row.get("comments", ""),
            }
        )
    keywords = list(target.get("matched_keywords") or [])
    if row.get("keyword") and row["keyword"] not in keywords:
        keywords.append(row["keyword"])
    target["matched_keywords"] = keywords
    if not target.get("author_id") and target.get("user_id") == "" and row.get("author_id"):
        target["user_id"] = row["author_id"]


def _write_users_csv(path: Path, users: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=[label for _, label in USER_CSV_FIELDS], lineterminator="\n"
        )
        writer.writeheader()
        for user in users:
            row = {
                "platform": user.get("platform", ""),
                "platform_label": user.get("platform_label", ""),
                "nickname": user.get("nickname", ""),
                "user_id": user.get("user_id", ""),
                "profile_url": user.get("profile_url", ""),
                "bio": user.get("bio", ""),
                "followers": user.get("followers", ""),
                "likes": user.get("likes", ""),
                "matched_keywords": " / ".join(user.get("matched_keywords") or []),
                "sample_post_titles": " | ".join(
                    post.get("title", "") for post in user.get("sample_posts") or [] if post.get("title")
                ),
                "sample_post_urls": " | ".join(
                    post.get("url", "") for post in user.get("sample_posts") or [] if post.get("url")
                ),
                "related_post_url": user.get("related_post_url", ""),
                "matched_reason": user.get("matched_reason", ""),
                "source": user.get("source", ""),
                "needs_verification": "是" if user.get("needs_verification", True) else "否",
            }
            writer.writerow({label: row[key] for key, label in USER_CSV_FIELDS})


def run_social_users(
    *,
    keywords: list[str],
    platforms: list[str] | None = None,
    limit_per_keyword: int = 8,
    max_users: int = 30,
    source_path: Path | None = None,
    provider: str = "auto",
    enrich_profiles: bool = True,
    output_dir: Path,
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    timeout: float = 120.0,
) -> dict[str, Any]:
    normalized_keywords = normalize_keywords(keywords)
    normalized_platforms = normalize_platforms(platforms)
    limit_per_keyword = max(1, min(20, int(limit_per_keyword)))
    max_users = max(1, min(80, int(max_users)))
    provider = str(provider or "auto").strip().lower()
    if provider not in {"auto", "import", "http", "web"}:
        raise SocialUsersError(f"不支持的搜索提供方：{provider}")
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    providers: list[str] = []

    posts_result: dict[str, Any] | None = None
    post_rows: list[dict[str, Any]] = []
    try:
        posts_result = run_social_search(
            keywords=normalized_keywords,
            platforms=normalized_platforms,
            limit_per_keyword=limit_per_keyword,
            source_path=source_path,
            provider=provider,
            output_dir=output_dir / "posts",
            api_key=api_key,
            model=model,
            base_url=base_url,
            timeout=timeout,
        )
        results_json_path = Path(str(posts_result.get("results_json") or ""))
        if results_json_path.is_file():
            post_rows = json.loads(results_json_path.read_text(encoding="utf-8"))
        if not isinstance(post_rows, list):
            post_rows = []
        if not post_rows:
            post_rows = list(posts_result.get("results_preview") or [])
        providers.extend(str(posts_result.get("summary", {}).get("provider") or "").split("+"))
        for item in posts_result.get("summary", {}).get("errors", []) or []:
            message = f"作品检索：{item}"
            if message not in errors:
                errors.append(message)
    except SocialSearchError as exc:
        errors.append(f"作品检索失败：{exc}")
    except Exception as exc:
        errors.append(f"作品检索失败：{type(exc).__name__}: {exc}")

    profile_rows: list[dict[str, Any]] = []
    if enrich_profiles:
        if provider in {"import"} or (source_path is not None and provider == "auto"):
            errors.append("导入模式未执行联网补全用户主页；仅从导入作品聚合作者。")
        elif not api_key or not model:
            errors.append("未配置 API Key/模型，跳过公开用户主页的联网补全；仅保留作品作者信息。")
        else:
            try:
                profile_rows, profile_errors, profile_providers = _profile_search_from_web(
                    normalized_keywords,
                    normalized_platforms,
                    max(1, min(10, max_users)),
                    api_key=api_key,
                    model=model,
                    base_url=base_url,
                    timeout=timeout,
                )
                errors.extend(profile_errors)
                providers.extend(profile_providers)
            except Exception as exc:
                errors.append(f"公开用户主页补全失败：{type(exc).__name__}: {exc}")

    users_by_key: dict[str, dict[str, Any]] = {}
    nickname_index: dict[str, str] = {}
    order: list[str] = []

    def key_for(row: dict[str, Any]) -> str:
        platform = row.get("platform", "")
        user_id = _clean(row.get("user_id") or row.get("author_id"), 100)
        nickname = _clean(row.get("nickname") or row.get("author_name"), 60).lower()
        profile_url = _clean(row.get("profile_url"), 500).split("?")[0].rstrip("/").lower()
        if profile_url:
            return f"url:{platform}:{profile_url}"
        if user_id:
            return f"id:{platform}:{user_id}"
        return f"name:{platform}:{nickname}"

    for row in post_rows:
        user = _user_from_post(row)
        if not user:
            continue
        key = key_for({**row, "nickname": user["nickname"], "user_id": user["user_id"]})
        if key not in users_by_key:
            users_by_key[key] = user
            order.append(key)
            nickname_index.setdefault(f"{user['platform']}:{user['nickname'].lower()}", key)
        else:
            _merge_post(users_by_key[key], row)

    for row in profile_rows:
        key = key_for(row)
        alias = f"{row['platform']}:{row['nickname'].lower()}"
        existing_key = nickname_index.get(alias)
        if existing_key is not None:
            _merge_user(users_by_key[existing_key], row)
            continue
        if key in users_by_key:
            _merge_user(users_by_key[key], row)
            nickname_index.setdefault(alias, key)
            continue
        users = {
            "platform": row["platform"],
            "platform_label": row["platform_label"],
            "nickname": row["nickname"],
            "user_id": row.get("user_id", ""),
            "profile_url": row.get("profile_url", ""),
            "bio": row.get("bio", ""),
            "followers": row.get("followers", ""),
            "likes": row.get("likes", ""),
            "matched_keywords": list(row.get("matched_keywords") or []),
            "sample_posts": [],
            "related_post_url": row.get("related_post_url", ""),
            "matched_reason": row.get("matched_reason", ""),
            "source": row.get("source", "profile_web_search"),
            "needs_verification": True,
        }
        users_by_key[key] = users
        nickname_index.setdefault(alias, key)
        order.append(key)

    users = [users_by_key[key] for key in order]
    users.sort(
        key=lambda item: (
            -len(item.get("matched_keywords") or []),
            -int(bool(item.get("profile_url"))),
            -int(bool(item.get("followers"))),
            -len(item.get("sample_posts") or []),
        )
    )
    users = users[:max_users]

    users_json = output_dir / "users.json"
    users_csv = output_dir / "users.csv"
    users_json.write_text(json.dumps(users, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_users_csv(users_csv, users)
    by_platform: dict[str, int] = {}
    for user in users:
        by_platform[user["platform"]] = by_platform.get(user["platform"], 0) + 1
    summary = {
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "keywords": normalized_keywords,
        "platforms": normalized_platforms,
        "limit_per_keyword": limit_per_keyword,
        "max_users": max_users,
        "provider": "+".join(sorted(set(providers))) if providers else provider,
        "enrich_profiles": bool(enrich_profiles),
        "post_count": len(post_rows),
        "user_count": len(users),
        "platform_user_counts": by_platform,
        "users_with_profile_url": sum(1 for user in users if user.get("profile_url")),
        "users_with_followers": sum(1 for user in users if user.get("followers")),
        "errors": errors,
        "files": [str(users_json), str(users_csv)],
        "posts_output_dir": str(output_dir / "posts") if posts_result else None,
        "note": (
            "用户信息来自公开作品检索与公开用户主页搜索，仅用于公开信息分析；"
            "昵称/粉丝数/简介等字段来自搜索结果，可能过期或不完整，使用前需人工核验，不得用于骚扰或绕过平台规则。"
        ),
    }
    summary_path = output_dir / "users_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "output_dir": str(output_dir),
        "users_json": str(users_json),
        "users_csv": str(users_csv),
        "summary_json": str(summary_path),
        "summary": summary,
        "users_preview": users[:20],
    }
