import json
from datetime import date, datetime, timedelta

from opc_agent.outputs import read_jsonl
from opc_agent.time_filter import run_time_filter


def _record(comment_id: str, raw_time):
    return {
        "comment_id": comment_id,
        "row_index": int(comment_id[1:]),
        "user_id": "u" + comment_id,
        "nickname": "测试",
        "content": "内容",
        "comment_time_raw": raw_time,
        "source_url": None,
        "ip_location": None,
        "comment_date": None,
        "days_ago": None,
        "freshness": None,
    }


def test_ninety_days_is_inclusive_and_invalid_times_drop(tmp_path, rules):
    today = date(2026, 12, 19)
    normalized = tmp_path / "00_normalized.jsonl"
    records = [
        _record("c1", "2026-12-19 10:00"),
        _record("c2", (today - timedelta(days=90)).isoformat() + " 10:00"),
        _record("c3", (today - timedelta(days=91)).isoformat() + " 10:00"),
        _record("c4", None),
        _record("c5", "not-a-date"),
        _record("c6", "2026-12-25 10:00"),
    ]
    normalized.write_text(
        "\n".join(json.dumps(record, ensure_ascii=False) for record in records) + "\n",
        encoding="utf-8",
    )
    out = tmp_path / "run"
    out.mkdir()
    result = run_time_filter(
        normalized,
        out,
        rules,
        today=today,
        now=datetime(2026, 12, 19, 12, 0),
    )
    assert result["passed"] == 2
    assert result["dropped"] == 4
    assert result["drop_reasons"] == {
        "older_than_max_age": 1,
        "missing_time": 1,
        "unparseable_time": 1,
        "future_date": 1,
    }
    passed = read_jsonl(out / "01_time_pass.jsonl")
    assert {row["comment_id"] for row in passed} == {"c1", "c2"}
    by_id = {row["comment_id"]: row for row in passed}
    assert by_id["c1"]["freshness"] == 100
    assert by_id["c2"]["freshness"] == 0
    assert by_id["c1"]["days_ago"] == 0
    dropped = read_jsonl(out / "01_time_drop.jsonl")
    assert all("drop_reason" in row and "drop_stage" in row for row in dropped)


def test_relative_days_are_supported(tmp_path, rules):
    today = date(2026, 12, 19)
    normalized = tmp_path / "00_normalized.jsonl"
    normalized.write_text(json.dumps(_record("c1", "3天前"), ensure_ascii=False) + "\n", encoding="utf-8")
    out = tmp_path / "run"
    out.mkdir()
    result = run_time_filter(normalized, out, rules, today=today)
    assert result["passed"] == 1
    row = read_jsonl(out / "01_time_pass.jsonl")[0]
    assert row["days_ago"] == 3


def test_relative_time_with_clock_suffix_is_supported(tmp_path, rules):
    """小红书评论常见「昨天 23:08」「3天前 12:30」这类带时刻后缀的相对时间。"""
    today = date(2026, 12, 19)
    normalized = tmp_path / "00_normalized.jsonl"
    records = [_record("c1", "昨天 23:08"), _record("c2", "3天前 12:30")]
    normalized.write_text(
        "\n".join(json.dumps(record, ensure_ascii=False) for record in records) + "\n",
        encoding="utf-8",
    )
    out = tmp_path / "run"
    out.mkdir()
    result = run_time_filter(normalized, out, rules, today=today)
    assert result["passed"] == 2
    by_id = {row["comment_id"]: row for row in read_jsonl(out / "01_time_pass.jsonl")}
    assert by_id["c1"]["days_ago"] == 1
    assert by_id["c2"]["days_ago"] == 3
