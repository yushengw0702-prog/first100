from __future__ import annotations

import csv
import io
import json
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Iterator

TARGET_FIELDS = (
    "user_id",
    "nickname",
    "content",
    "comment_time",
    "source_url",
    "ip_location",
)

FIELD_ALIASES: dict[str, set[str]] = {
    "user_id": {
        "userid",
        "user_id",
        "uid",
        "用户id",
        "用户编号",
        "作者id",
        "authorid",
        "author_id",
        "from_user_id",
        "用户",
    },
    "nickname": {
        "nickname",
        "nick",
        "username",
        "user_name",
        "name",
        "昵称",
        "用户名",
        "用户昵称",
        "作者昵称",
        "作者",
    },
    "content": {
        "content",
        "comment",
        "commenttext",
        "comment_text",
        "text",
        "body",
        "message",
        "评论",
        "评论内容",
        "评论原文",
        "内容",
    },
    "comment_time": {
        "commenttime",
        "comment_time",
        "time",
        "createtime",
        "create_time",
        "createdat",
        "created_at",
        "timestamp",
        "datetime",
        "评论时间",
        "发布时间",
        "发表时间",
        "时间",
        "日期",
    },
    "source_url": {
        "sourceurl",
        "source_url",
        "url",
        "posturl",
        "post_url",
        "videourl",
        "video_url",
        "link",
        "来源链接",
        "内容链接",
        "作品链接",
        "所在链接",
        "链接",
    },
    "ip_location": {
        "iplocation",
        "ip_location",
        "ip",
        "ip属地",
        "ip地址",
        "属地",
        "location",
        "位置",
    },
}


def _norm_header(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).strip().lower()
    return "".join(ch for ch in text if ch not in {" ", "\t", "_", "-", ".", "：", ":"})


NORMALIZED_ALIASES: dict[str, set[str]] = {
    target: {_norm_header(alias) for alias in aliases}
    for target, aliases in FIELD_ALIASES.items()
}


def _read_text(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"无法用 UTF-8/UTF-8-BOM/GB18030 读取输入文件：{path}")


def _iter_csv_rows(text: str) -> Iterator[dict[str, Any]]:
    if not text.strip():
        return
    sample = text.splitlines()[0]
    delimiter = ","
    try:
        delimiter = csv.Sniffer().sniff(sample, delimiters=",\t;|").delimiter
    except csv.Error:
        if "\t" in sample and "," not in sample:
            delimiter = "\t"
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        raise ValueError("输入 CSV 没有表头")
    for row in reader:
        yield dict(row)


def _iter_json_rows(text: str, path: Path) -> Iterator[dict[str, Any]]:
    stripped = text.strip()
    if not stripped:
        return
    if path.suffix.lower() == ".jsonl" or not stripped.startswith(("[", "{")):
        for line in stripped.splitlines():
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                yield {"__invalid_json__": str(exc), "__raw_line__": line}
                continue
            yield item
        return
    data = json.loads(stripped)
    if isinstance(data, dict):
        for key in ("comments", "data", "items", "records"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            raise ValueError("JSON 顶层是对象，但找不到 comments/data/items/records 列表")
    if not isinstance(data, list):
        raise ValueError("JSON 输入必须是对象数组，或包含 comments/data/items/records 列表")
    for item in data:
        yield item


def iter_input_rows(path: Path) -> Iterator[dict[str, Any]]:
    text = _read_text(path)
    if path.suffix.lower() in {".json", ".jsonl"}:
        yield from _iter_json_rows(text, path)
    else:
        yield from _iter_csv_rows(text)


def _header_mapping(
    headers: list[str],
    column_map: dict[str, str] | None = None,
) -> tuple[dict[str, str | None], list[str]]:
    mapping: dict[str, str | None] = {field: None for field in TARGET_FIELDS}
    normalized_headers = {_norm_header(header): header for header in headers}
    unmapped: list[str] = []

    if column_map:
        for target, source in column_map.items():
            if target not in TARGET_FIELDS:
                raise ValueError(f"column-map 中有未知目标字段：{target}")
            if source not in headers:
                raise ValueError(f"column-map 映射的源列不存在：{source}")
            mapping[target] = source

    for target in TARGET_FIELDS:
        if mapping[target] is not None:
            continue
        for alias in NORMALIZED_ALIASES[target]:
            if alias in normalized_headers:
                mapping[target] = normalized_headers[alias]
                break

    mapped_sources = {source for source in mapping.values() if source}
    for header in headers:
        if header not in mapped_sources:
            unmapped.append(header)
    return mapping, unmapped


def _text_or_none(value: Any, strip: bool = True) -> str | None:
    if value is None:
        return None
    text = str(value)
    if strip:
        text = text.strip()
    return text if text != "" else None


def normalize_input(
    input_path: Path,
    out_dir: Path,
    column_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    all_rows = list(iter_input_rows(input_path))
    first_object = next((row for row in all_rows if isinstance(row, dict) and "__invalid_json__" not in row), None)
    headers = list(first_object.keys()) if first_object else []
    mapping, unmapped = _header_mapping(headers, column_map)

    missing_required_columns = [field for field in ("user_id", "content") if not mapping[field]]
    if missing_required_columns:
        raise ValueError(
            "无法从表头识别必需字段 "
            + ", ".join(missing_required_columns)
            + f"。检测到的表头：{headers}。请用 --column-map 指定映射，例如 "
            + '{"user_id":"你的用户列名","content":"你的评论列名"}'
        )

    normalized_path = out_dir / "00_normalized.jsonl"
    invalid_path = out_dir / "00_invalid_input.jsonl"
    stats: Counter[str] = Counter()
    invalid_reasons: Counter[str] = Counter()
    mapping_doc: dict[str, Any] = {
        "input": str(input_path),
        "headers": headers,
        "mapping": mapping,
        "unmapped_headers": unmapped,
        "required_columns_missing": missing_required_columns,
    }
    (out_dir / "column_mapping.json").write_text(
        json.dumps(mapping_doc, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    with normalized_path.open("w", encoding="utf-8") as normalized_handle, invalid_path.open(
        "w", encoding="utf-8"
    ) as invalid_handle:
        for row_index, row in enumerate(all_rows, start=1):
            stats["total_input"] += 1
            if not isinstance(row, dict):
                invalid_reasons["row_not_object"] += 1
                invalid_handle.write(
                    json.dumps(
                        {
                            "comment_id": f"c{row_index:06d}",
                            "row_index": row_index,
                            "reasons": ["row_not_object"],
                            "raw": row,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                continue
            if "__invalid_json__" in row:
                invalid_reasons["invalid_json"] += 1
                invalid_handle.write(
                    json.dumps(
                        {
                            "comment_id": f"c{row_index:06d}",
                            "row_index": row_index,
                            "reasons": ["invalid_json"],
                            "raw": row,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                continue

            source = {target: row.get(column) if column else None for target, column in mapping.items()}
            user_id = _text_or_none(source["user_id"])
            nickname = _text_or_none(source["nickname"])
            content = _text_or_none(source["content"], strip=False)
            comment_time = _text_or_none(source["comment_time"])
            source_url = _text_or_none(source["source_url"])
            ip_location = _text_or_none(source["ip_location"])

            reasons: list[str] = []
            if user_id is None:
                reasons.append("missing_user_id")
            if content is None or content.strip() == "":
                reasons.append("missing_content")
            if reasons:
                for reason in reasons:
                    invalid_reasons[reason] += 1
                invalid_handle.write(
                    json.dumps(
                        {
                            "comment_id": f"c{row_index:06d}",
                            "row_index": row_index,
                            "reasons": reasons,
                            "user_id": user_id,
                            "nickname": nickname,
                            "content": content,
                            "comment_time": comment_time,
                            "source_url": source_url,
                            "ip_location": ip_location,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                continue

            record = {
                "comment_id": f"c{row_index:06d}",
                "row_index": row_index,
                "user_id": user_id,
                "nickname": nickname,
                "content": content,
                "comment_time_raw": comment_time,
                "source_url": source_url,
                "ip_location": ip_location,
                "comment_date": None,
                "days_ago": None,
                "freshness": None,
            }
            normalized_handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            stats["valid_input"] += 1
            if nickname is None:
                stats["missing_nickname"] += 1
            if comment_time is None:
                stats["missing_time"] += 1
            if source_url is None:
                stats["missing_source_url"] += 1
            if ip_location is None:
                stats["missing_ip_location"] += 1

    return {
        "total_input": stats["total_input"],
        "valid_input": stats["valid_input"],
        "invalid_input": stats["total_input"] - stats["valid_input"],
        "invalid_reasons": dict(invalid_reasons),
        "missing_nickname": stats["missing_nickname"],
        "missing_time": stats["missing_time"],
        "missing_source_url": stats["missing_source_url"],
        "missing_ip_location": stats["missing_ip_location"],
        "column_mapping": mapping,
        "unmapped_headers": unmapped,
        "normalized_path": str(normalized_path),
        "invalid_path": str(invalid_path),
    }
