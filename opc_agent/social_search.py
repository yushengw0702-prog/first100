from __future__ import annotations

import csv
import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from openai import OpenAI
from pydantic import BaseModel, Field


class SocialSearchError(RuntimeError):
    pass


PLATFORM_LABELS = {"douyin": "抖音", "xiaohongshu": "小红书"}
PLATFORM_ALIASES = {
    "douyin": "douyin",
    "dy": "douyin",
    "抖音": "douyin",
    "xiaohongshu": "xiaohongshu",
    "xhs": "xiaohongshu",
    "小红书": "xiaohongshu",
    "redbook": "xiaohongshu",
}

ALLOWED_PLATFORM_DOMAINS = {
    "douyin": ("douyin.com", "iesdouyin.com", "v.douyin.com"),
    "xiaohongshu": ("xiaohongshu.com", "xhslink.com"),
}


class WebSearchItem(BaseModel):
    title: str
    author_name: str = ""
    url: str
    summary: str = ""
    likes: str = ""
    comments: str = ""


class WebSearchBatch(BaseModel):
    results: list[WebSearchItem] = Field(default_factory=list)

FIELD_ALIASES = {
    "title": ("title", "标题", "note_title", "video_title", "name"),
    "url": ("url", "link", "share_url", "shareUrl", "note_url", "video_url", "web_url", "链接"),
    "author_name": ("author_name", "author", "nickname", "nick", "作者", "用户昵称", "user_name"),
    "author_id": ("author_id", "authorId", "uid", "user_id", "sec_uid", "作者id", "用户id"),
    "description": ("description", "desc", "content", "摘要", "简介", "subtitle"),
    "likes": ("likes", "like_count", "likeCount", "digg_count", "点赞", "点赞数"),
    "comments": ("comments", "comment_count", "commentCount", "评论", "评论数"),
    "collected_at": ("collected_at", "time", "date", "发布时间", "采集时间"),
    "keyword": ("keyword", "关键词", "search_keyword"),
    "platform": ("platform", "平台"),
}

CSV_FIELDS = [
    ("platform", "platform"),
    ("platform_label", "平台"),
    ("keyword", "关键词"),
    ("title", "标题"),
    ("author_name", "作者"),
    ("author_id", "作者ID"),
    ("url", "链接"),
    ("description", "摘要"),
    ("likes", "点赞"),
    ("comments", "评论"),
    ("collected_at", "时间"),
    ("source", "来源"),
]


def normalize_platform(value: Any) -> str:
    text = str(value or "").strip().lower()
    return PLATFORM_ALIASES.get(text, "")


def normalize_keywords(values: list[str] | tuple[str, ...] | None) -> list[str]:
    result: list[str] = []
    for value in values or []:
        keyword = re.sub(r"\s+", " ", str(value or "")).strip()
        if keyword and keyword not in result:
            result.append(keyword)
    if not result:
        raise SocialSearchError("至少需要一个关键词。")
    if len(result) > 12:
        raise SocialSearchError("关键词最多 12 个。")
    return result


def normalize_platforms(values: list[str] | None) -> list[str]:
    result: list[str] = []
    for value in values or []:
        platform = normalize_platform(value)
        if platform and platform not in result:
            result.append(platform)
    if not result:
        result = ["douyin", "xiaohongshu"]
    for value in values or []:
        if not normalize_platform(value):
            raise SocialSearchError(f"不支持的平台：{value}。支持 douyin、xiaohongshu。")
    return result


def _first(record: dict[str, Any], aliases: tuple[str, ...]) -> Any:
    for alias in aliases:
        if alias in record and record[alias] not in (None, ""):
            return record[alias]
    lowered = {str(key).strip().lower(): value for key, value in record.items()}
    for alias in aliases:
        key = alias.lower()
        if key in lowered and lowered[key] not in (None, ""):
            return lowered[key]
    return ""


def _text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _record_key(record: dict[str, Any]) -> str:
    url = record.get("url") or ""
    if url:
        return f"url:{url}"
    return f"title:{record.get('title')}|{record.get('author_name')}"


def normalize_search_record(
    raw: dict[str, Any],
    *,
    keyword: str,
    platform: str,
    source: str,
) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    title = _text(_first(raw, FIELD_ALIASES["title"]))
    description = _text(_first(raw, FIELD_ALIASES["description"]))
    url = _text(_first(raw, FIELD_ALIASES["url"]))
    author_name = _text(_first(raw, FIELD_ALIASES["author_name"]))
    if not (title or description or url):
        return None
    return {
        "platform": platform,
        "platform_label": PLATFORM_LABELS.get(platform, platform),
        "keyword": keyword,
        "title": title,
        "author_name": author_name,
        "author_id": _text(_first(raw, FIELD_ALIASES["author_id"])),
        "url": url,
        "description": description[:800],
        "likes": _text(_first(raw, FIELD_ALIASES["likes"])),
        "comments": _text(_first(raw, FIELD_ALIASES["comments"])),
        "collected_at": _text(_first(raw, FIELD_ALIASES["collected_at"])),
        "source": source,
    }


def _read_text(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise SocialSearchError(f"无法读取搜索导入文件：{path}")


def _extract_result_list(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("results", "data", "items", "records"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
            if isinstance(value, dict):
                nested = _extract_result_list(value)
                if nested:
                    return nested
    return []


def load_import_results(path: Path) -> tuple[list[dict[str, Any]], int]:
    text = _read_text(path)
    suffix = path.suffix.lower()
    skipped = 0
    records: list[dict[str, Any]] = []
    if suffix in {".json", ".jsonl"} or text.lstrip().startswith(("[", "{")):
        if suffix == ".jsonl" or not text.lstrip().startswith(("[", "{")):
            raw_items = []
            for line in text.splitlines():
                if not line.strip():
                    continue
                try:
                    raw_items.append(json.loads(line))
                except json.JSONDecodeError:
                    skipped += 1
        else:
            try:
                raw_items = _extract_result_list(json.loads(text))
            except json.JSONDecodeError as exc:
                raise SocialSearchError(f"搜索导入文件不是合法 JSON：{exc}") from exc
        for raw in raw_items:
            if isinstance(raw, dict):
                records.append(raw)
            else:
                skipped += 1
    else:
        reader = csv.DictReader(text.splitlines())
        if not reader.fieldnames:
            raise SocialSearchError("搜索导入 CSV 没有表头。")
        for row in reader:
            records.append(dict(row))
    return records, skipped


def search_from_import(
    path: Path,
    keywords: list[str],
    platforms: list[str],
    limit_per_keyword: int,
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    raw_records, skipped = load_import_results(path)
    results: list[dict[str, Any]] = []
    errors: list[str] = []
    seen_by_pair: dict[tuple[str, str], set[str]] = {}
    for platform in platforms:
        for keyword in keywords:
            seen = seen_by_pair.setdefault((platform, keyword), set())
            count = 0
            for raw in raw_records:
                raw_platform = normalize_platform(_first(raw, FIELD_ALIASES["platform"]))
                if raw_platform != platform:
                    continue
                raw_keyword = _text(_first(raw, FIELD_ALIASES["keyword"]))
                if raw_keyword:
                    if keyword.lower() not in raw_keyword.lower():
                        continue
                else:
                    haystack = " ".join(
                        _text(_first(raw, FIELD_ALIASES[field]))
                        for field in ("title", "description", "author_name")
                    ).lower()
                    if keyword.lower() not in haystack:
                        continue
                normalized = normalize_search_record(
                    raw, keyword=keyword, platform=platform, source="import"
                )
                if not normalized:
                    continue
                key = _record_key(normalized)
                if key in seen:
                    continue
                seen.add(key)
                results.append(normalized)
                count += 1
                if count >= limit_per_keyword:
                    break
    if skipped:
        errors.append(f"导入文件中有 {skipped} 条记录不是有效对象，已跳过。")
    return results, errors, ["import"]


def search_from_http(
    keywords: list[str],
    platforms: list[str],
    limit_per_keyword: int,
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    url = os.getenv("SOCIAL_SEARCH_API_URL", "").strip()
    if not url:
        raise SocialSearchError(
            "未配置授权搜索数据源 SOCIAL_SEARCH_API_URL。抖音/小红书的关键词搜索需要官方 API、授权数据服务，"
            "或使用带关键词过滤的导入文件；请先配置搜索服务，不能绕过平台登录直接抓取。"
        )
    api_key = os.getenv("SOCIAL_SEARCH_API_KEY", "").strip()
    timeout = float(os.getenv("SOCIAL_SEARCH_TIMEOUT", "30"))
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    results: list[dict[str, Any]] = []
    errors: list[str] = []
    providers: list[str] = []
    for platform in platforms:
        for keyword in keywords:
            try:
                response = httpx.post(
                    url,
                    headers=headers,
                    json={"keyword": keyword, "platform": platform, "limit": limit_per_keyword},
                    timeout=timeout,
                )
                response.raise_for_status()
                payload = response.json()
            except Exception as exc:
                message = f"{platform}/{keyword} 检索失败：{type(exc).__name__}: {exc}"
                if api_key:
                    message = message.replace(api_key, "***")
                errors.append(message)
                continue
            providers.append("http")
            raw_records = _extract_result_list(payload)
            seen: set[str] = set()
            count = 0
            for raw in raw_records:
                normalized = normalize_search_record(
                    raw, keyword=keyword, platform=platform, source="http"
                )
                if not normalized:
                    continue
                key = _record_key(normalized)
                if key in seen:
                    continue
                seen.add(key)
                results.append(normalized)
                count += 1
                if count >= limit_per_keyword:
                    break
    return results, errors, providers


def _allowed_platform_url(platform: str, url: str) -> bool:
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
        if host == "v.douyin.com":
            return True
        return path.startswith(("/video/", "/note/", "/share/video/"))
    if platform == "xiaohongshu":
        if host == "xhslink.com" or host.endswith(".xhslink.com"):
            return True
        return path.startswith(("/explore/", "/discovery/item/"))
    return True


def _has_web_search_call(response: Any) -> bool:
    for item in getattr(response, "output", []) or []:
        if getattr(item, "type", None) == "web_search_call":
            return True
    return False


def _has_web_search_evidence(response: Any) -> bool:
    """判断响应是否真的执行过联网搜索。

    标准 Responses API 会返回 web_search_call 输出项；部分 OpenAI 兼容网关不返回该项，
    只返回 message/reasoning 文本。存在 message/reasoning 输出时按兼容模式接受。
    """
    if _has_web_search_call(response):
        return True
    return any(
        getattr(item, "type", None) in {"message", "reasoning"}
        for item in (getattr(response, "output", None) or [])
    )


def _extract_json_object(text: str) -> dict[str, Any]:
    """从模型文本中尽量抽出 JSON 对象（兼容 ```json 代码围栏与前后说明文字）。"""
    raw = str(text or "").strip()
    if not raw:
        raise ValueError("空响应")
    candidates = [item.strip() for item in re.findall(r"```(?:json)?\s*(.*?)```", raw, flags=re.S)]
    candidates.append(raw)
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except Exception:
            continue
        if isinstance(value, dict):
            return value
    decoder = json.JSONDecoder()
    for index, char in enumerate(raw):
        if char != "{":
            continue
        try:
            value, _end = decoder.raw_decode(raw[index:])
        except Exception:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError("响应里没有可解析的 JSON 对象")


def _response_text(response: Any) -> str:
    text = str(getattr(response, "output_text", "") or "").strip()
    if text:
        return text
    chunks: list[str] = []
    for item in getattr(response, "output", []) or []:
        for content in getattr(item, "content", []) or []:
            if isinstance(content, dict):
                value = content.get("text")
            else:
                value = getattr(content, "text", None)
            if value:
                chunks.append(str(value))
    return "\n".join(chunks).strip()


def _call_web_search_structured(
    client: Any,
    *,
    model: str,
    prompt: str,
    schema: type[BaseModel],
    max_output_tokens: int = 5000,
) -> tuple[Any | None, Any | None, list[str]]:
    """Call Responses structured output, with higher-token retry and plain-JSON fallback.

    Some gateways/models fail structured parsing when web search output is long or include
    citation noise. The fallback keeps the same web_search tool but asks for plain JSON and
    validates it against the Pydantic schema, so social search does not silently collapse to 0.
    """
    errors: list[str] = []
    response: Any | None = None
    attempts = [max(2000, int(max_output_tokens)), 7000]
    for index, tokens in enumerate(attempts):
        call_prompt = prompt
        if index > 0:
            call_prompt = prompt + "\n请减少条目数量（最多 3 条），优先保证 JSON/结构化结果完整、不要截断。"
        try:
            response = client.responses.parse(
                model=model,
                tools=[{"type": "web_search_preview"}],
                input=call_prompt,
                text_format=schema,
                max_output_tokens=tokens,
                store=False,
            )
        except Exception as exc:
            errors.append(f"结构化调用失败（{type(exc).__name__}: {exc}）")
            response = None
            continue
        parsed = getattr(response, "output_parsed", None)
        if parsed is not None:
            return parsed, response, errors
        errors.append("结构化输出为空")
    create = getattr(getattr(client, "responses", None), "create", None)
    if callable(create):
        try:
            schema_text = json.dumps(schema.model_json_schema(), ensure_ascii=False)
            fallback_prompt = (
                prompt
                + "\n\n请使用联网搜索后只输出一个合法 JSON 对象，不要 markdown 代码块，不要解释；"
                + "字段必须严格符合以下 JSON Schema，字段缺失时用空字符串/空数组，最多返回 3 条：\n"
                + schema_text
            )
            response = create(
                model=model,
                tools=[{"type": "web_search_preview"}],
                input=fallback_prompt,
                max_output_tokens=max(7000, int(max_output_tokens)),
                store=False,
            )
            text = _response_text(response)
            parsed = schema.model_validate(_extract_json_object(text))
            return parsed, response, errors
        except Exception as exc:
            errors.append(f"纯文本 JSON 兜底失败（{type(exc).__name__}: {exc}）")
    return None, response, errors


def search_from_web(
    keywords: list[str],
    platforms: list[str],
    limit_per_keyword: int,
    *,
    api_key: str | None,
    model: str | None,
    base_url: str | None = None,
    timeout: float = 120.0,
    client: Any | None = None,
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    if client is None:
        if not api_key or not model:
            raise SocialSearchError(
                "联网搜索需要 API Key 和模型；请先在网站设置中填写，或改用 source_path 导入检索结果。"
            )
        client = OpenAI(
            api_key=api_key,
            base_url=base_url or None,
            timeout=timeout,
            max_retries=2,
        )
    results: list[dict[str, Any]] = []
    errors: list[str] = []
    providers: list[str] = []
    max_output_tokens = int(os.getenv("SOCIAL_SEARCH_MAX_OUTPUT_TOKENS", "5000") or 5000)
    for platform in platforms:
        label = PLATFORM_LABELS.get(platform, platform)
        domains = "、".join(ALLOWED_PLATFORM_DOMAINS.get(platform, (platform,)))
        for keyword in keywords:
            prompt = (
                f"请使用联网搜索查找{label}上关于关键词「{keyword}」的公开作品，最多 {limit_per_keyword} 条。"
                f"只返回来源于 {domains} 域名的结果；优先返回作品页（抖音视频/图文、小红书笔记），"
                "不要话题页、聚合页、短剧页或登录页。每条返回 title、author_name、url、summary、likes、comments，"
                "标题、作者和摘要尽可能填写；看不到的字段留空；不要编造。找不到就返回空 results。"
            )
            parsed, response, call_errors = _call_web_search_structured(
                client,
                model=str(model or ""),
                prompt=prompt,
                schema=WebSearchBatch,
                max_output_tokens=max_output_tokens,
            )
            if parsed is None:
                detail = "；".join(call_errors[-2:]) if call_errors else "没有返回可解析结果"
                errors.append(f"{platform}/{keyword} 联网搜索解析失败：{detail}")
                continue
            if response is None or not _has_web_search_evidence(response):
                errors.append(f"{platform}/{keyword} 没有执行联网搜索，结果已丢弃。")
                continue
            providers.append("openai_web_search")
            seen: set[str] = set()
            count = 0
            filtered = 0
            for item in parsed.results:
                url = _text(item.url)
                if not _allowed_platform_url(platform, url):
                    filtered += 1
                    continue
                if not (_text(item.title) or _text(item.summary)):
                    filtered += 1
                    continue
                record = normalize_search_record(
                    {
                        "title": item.title,
                        "author_name": item.author_name,
                        "url": url,
                        "description": item.summary,
                        "likes": item.likes,
                        "comments": item.comments,
                    },
                    keyword=keyword,
                    platform=platform,
                    source="openai_web_search",
                )
                if not record:
                    continue
                key = _record_key(record)
                if key in seen:
                    continue
                seen.add(key)
                results.append(record)
                count += 1
                if count >= limit_per_keyword:
                    break
            if filtered:
                errors.append(
                    f"{platform}/{keyword} 有 {filtered} 条结果不是允许的平台作品链接，已过滤。"
                )
    return results, errors, providers


def run_social_search(
    *,
    keywords: list[str],
    platforms: list[str] | None = None,
    limit_per_keyword: int = 10,
    source_path: Path | None = None,
    provider: str = "auto",
    output_dir: Path,
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    timeout: float = 120.0,
) -> dict[str, Any]:
    normalized_keywords = normalize_keywords(keywords)
    normalized_platforms = normalize_platforms(platforms)
    limit_per_keyword = max(1, min(50, int(limit_per_keyword)))
    provider = str(provider or "auto").strip().lower()
    if provider not in {"auto", "import", "http", "web"}:
        raise SocialSearchError(f"不支持的搜索提供方：{provider}")
    if source_path is not None and provider in {"auto", "import"}:
        results, errors, providers = search_from_import(
            Path(source_path), normalized_keywords, normalized_platforms, limit_per_keyword
        )
    elif provider == "http" or (provider == "auto" and os.getenv("SOCIAL_SEARCH_API_URL", "").strip()):
        results, errors, providers = search_from_http(
            normalized_keywords, normalized_platforms, limit_per_keyword
        )
    elif provider in {"auto", "web"}:
        results, errors, providers = search_from_web(
            normalized_keywords,
            normalized_platforms,
            limit_per_keyword,
            api_key=api_key,
            model=model,
            base_url=base_url,
            timeout=timeout,
        )
    else:
        raise SocialSearchError("provider=import 需要 source_path。")

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    results_json = output_dir / "search_results.json"
    results_csv = output_dir / "search_results.csv"
    results_json.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    with results_csv.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=[label for _, label in CSV_FIELDS], lineterminator="\n")
        writer.writeheader()
        for row in results:
            writer.writerow({label: row.get(key) or "" for key, label in CSV_FIELDS})
    counts: dict[str, int] = {}
    by_pair: dict[str, int] = {}
    for row in results:
        counts[row["platform"]] = counts.get(row["platform"], 0) + 1
        pair = f"{row['platform']}/{row['keyword']}"
        by_pair[pair] = by_pair.get(pair, 0) + 1
    summary = {
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "provider": providers[0] if providers else provider,
        "keywords": normalized_keywords,
        "platforms": normalized_platforms,
        "limit_per_keyword": limit_per_keyword,
        "result_count": len(results),
        "platform_counts": counts,
        "keyword_platform_counts": by_pair,
        "errors": errors,
        "source_path": str(source_path) if source_path else None,
        "files": [str(results_json), str(results_csv)],
        "note": "结果来自已配置的授权/导入/联网数据源；不是绕过平台登录的直连抓取。公开检索结果需要人工核验。",
    }
    (output_dir / "search_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {
        "output_dir": str(output_dir),
        "results_json": str(results_json),
        "results_csv": str(results_csv),
        "summary": summary,
        "results_preview": results[:30],
    }
