from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from dateutil import parser as date_parser


def _parse_text_date(text: str, today: date, now: datetime) -> date | None:
    raw = text.strip()
    if not raw:
        return None

    # 小红书等平台的相对时间常带时刻后缀：如「昨天 23:08」「3天前 12:30」。
    relative_raw = re.sub(r"\s+\d{1,2}:\d{2}(?::\d{2})?$", "", raw).strip()

    if relative_raw in {"今天", "今日", "刚刚"}:
        return today
    if relative_raw in {"昨天", "昨日"}:
        return today - timedelta(days=1)
    if relative_raw == "前天":
        return today - timedelta(days=2)

    match = re.fullmatch(r"(\d+)\s*天前", relative_raw)
    if match:
        return today - timedelta(days=int(match.group(1)))
    match = re.fullmatch(r"(\d+)\s*周(?:前|之前)", relative_raw)
    if match:
        return today - timedelta(days=7 * int(match.group(1)))
    match = re.fullmatch(r"(\d+)\s*(秒|分钟|小时)前", relative_raw)
    if match:
        amount = int(match.group(1))
        unit = match.group(2)
        if unit == "秒":
            delta = timedelta(seconds=amount)
        elif unit == "分钟":
            delta = timedelta(minutes=amount)
        else:
            delta = timedelta(hours=amount)
        return (now - delta).date()

    if re.fullmatch(r"\d{10}|\d{13}", raw):
        timestamp = int(raw)
        if len(raw) == 13:
            timestamp /= 1000
        try:
            return datetime.fromtimestamp(timestamp).date()
        except (OverflowError, OSError, ValueError):
            return None

    candidate = raw
    candidate = candidate.replace("年", "-").replace("月", "-").replace("日", " ").replace("号", " ")
    has_year = bool(re.search(r"(?:19|20)\d{2}", candidate))
    try:
        default = datetime(today.year, today.month, today.day, 0, 0, 0)
        parsed = date_parser.parse(candidate, default=default, fuzzy=False)
    except (ValueError, OverflowError, TypeError):
        return None
    parsed_date = parsed.astimezone().date() if parsed.tzinfo else parsed.date()
    if not has_year and parsed_date > today:
        try:
            parsed_date = parsed_date.replace(year=parsed_date.year - 1)
        except ValueError:
            return None
    return parsed_date


def run_time_filter(
    normalized_path: Path,
    out_dir: Path,
    rules: dict[str, Any],
    today: date | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    today = today or date.today()
    now = now or datetime.now()
    max_age_days = int(rules["time"]["max_age_days"])
    pass_path = out_dir / "01_time_pass.jsonl"
    drop_path = out_dir / "01_time_drop.jsonl"
    reasons: Counter[str] = Counter()
    passed = 0
    dropped = 0

    with normalized_path.open("r", encoding="utf-8") as handle, pass_path.open(
        "w", encoding="utf-8"
    ) as pass_handle, drop_path.open("w", encoding="utf-8") as drop_handle:
        for line in handle:
            if not line.strip():
                continue
            record = json.loads(line)
            raw_time = record.get("comment_time_raw")
            parsed_date: date | None = None
            reason: str | None = None
            if raw_time is None or str(raw_time).strip() == "":
                reason = "missing_time"
            else:
                parsed_date = _parse_text_date(str(raw_time), today, now)
                if parsed_date is None:
                    reason = "unparseable_time"
            if reason is None and parsed_date is not None:
                days_ago = (today - parsed_date).days
                if days_ago < 0:
                    reason = "future_date"
                elif days_ago > max_age_days:
                    reason = "older_than_max_age"
                else:
                    freshness = int(round(100 * (1 - days_ago / max_age_days)))
                    record["comment_date"] = parsed_date.isoformat()
                    record["days_ago"] = days_ago
                    record["freshness"] = freshness
                    pass_handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                    passed += 1
                    continue

            reasons[reason or "unknown_time_error"] += 1
            dropped += 1
            record["drop_stage"] = "time_filter"
            record["drop_reason"] = reason or "unknown_time_error"
            if parsed_date is not None:
                record["comment_date"] = parsed_date.isoformat()
                record["days_ago"] = (today - parsed_date).days
            drop_handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    return {
        "date": today.isoformat(),
        "max_age_days": max_age_days,
        "input": passed + dropped,
        "passed": passed,
        "dropped": dropped,
        "drop_reasons": dict(reasons),
        "pass_path": str(pass_path),
        "drop_path": str(drop_path),
    }
