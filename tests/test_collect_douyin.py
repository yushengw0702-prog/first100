"""抖音评论采集脚本纯逻辑测试：解析、归一化、去重、CSV 输出（不联网、不开浏览器）。"""

from __future__ import annotations

import csv
import importlib.util
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = ROOT / "scripts" / "collect_douyin_comments.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("collect_douyin_comments", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


collector = _load_module()
TODAY = date(2026, 12, 19)


def test_sec_uid_from_href_strips_query():
    href = "https://www.douyin.com/user/MS4wLjABAAAAxyz?from=search&tab=1"
    assert collector.sec_uid_from_href(href) == "MS4wLjABAAAAxyz"
    assert collector.sec_uid_from_href("") == ""
    assert collector.sec_uid_from_href("https://www.douyin.com/video/123") == ""


def test_split_time_ip():
    assert collector.split_time_ip("4周前 · 浙江") == ("4周前", "浙江")
    assert collector.split_time_ip("2026-11-21") == ("2026-11-21", "")
    assert collector.split_time_ip("") == ("", "")


def test_parse_likes():
    assert collector.parse_likes("赞") == 0
    assert collector.parse_likes("") == 0
    assert collector.parse_likes("345") == 345
    assert collector.parse_likes("1.2万") == 12000
    assert collector.parse_likes("1,234") == 1234


def test_relative_to_absolute():
    assert collector.relative_to_absolute("4周前", TODAY) == "2026-11-21"
    assert collector.relative_to_absolute("3天前", TODAY) == "2026-12-16"
    assert collector.relative_to_absolute("昨天", TODAY) == "2026-12-18"
    assert collector.relative_to_absolute("刚刚", TODAY) == "2026-12-19"
    assert collector.relative_to_absolute("2小时前", TODAY) == "2026-12-19"
    assert collector.relative_to_absolute("11-17", TODAY) == "2026-11-17"
    assert collector.relative_to_absolute("01-05", TODAY) == "2026-01-05"
    assert collector.relative_to_absolute("12-31", TODAY) == "2025-12-31"
    assert collector.relative_to_absolute("2026-11-21", TODAY) == "2026-11-21"


def test_normalize_comment_matches_screen_fields():
    raw = {
        "comment_id": "7123456789",
        "content": " 这保温杯怎么买？求链接 ",
        "nickname": "小明同学",
        "user_href": "https://www.douyin.com/user/MS4wLjABAAAAxyz?from=comment",
        "time_ip": "4周前 · 浙江",
        "likes_text": "赞",
        "nested": True,
    }
    row = collector.normalize_comment(
        raw, "https://www.douyin.com/video/7710220604309278003", "保温杯测评", today=TODAY
    )
    assert row["user_id"] == "MS4wLjABAAAAxyz"
    assert row["user_id_type"] if "user_id_type" in row else True
    assert row["nickname"] == "小明同学"
    assert row["content"] == "这保温杯怎么买？求链接"
    assert row["comment_time"] == "2026-11-21"
    assert row["comment_time_raw"] == "4周前"
    assert row["ip_location"] == "浙江"
    assert row["original_comment_id"] == "7123456789"
    assert row["is_reply"] == "1"
    assert row["likes"] == 0
    assert list(row.keys()) == collector.CSV_FIELDS


def test_dedupe_and_zero_comment_manifest():
    items = [
        {"comment_id": "a1", "content": "第一条"},
        {"comment_id": "a1", "content": "重复应丢弃"},
        {"comment_id": "a2", "content": "第二条"},
    ]
    deduped = collector.dedupe_comments(items)
    assert [item["content"] for item in deduped] == ["第一条", "第二条"]

    rows, manifest = collector.build_rows(
        [
            ("https://www.douyin.com/video/111", "视频一", items),
            ("https://www.douyin.com/video/222", "视频二（无评论）", []),
        ],
        TODAY,
    )
    assert len(rows) == 2
    assert manifest[1]["comment_count"] == 0
    assert manifest[1]["video_id"] == "222"


def test_write_outputs_csv_roundtrip(tmp_path):
    prefix = tmp_path / "douyin_comments"
    raw_by_video = [
        (
            "https://www.douyin.com/video/7710220604309278003",
            "保温杯测评",
            [
                {
                    "comment_id": "c1",
                    "content": "用了两周就漏水了，哪里能买到好用的？",
                    "nickname": "阿珍",
                    "user_href": "https://www.douyin.com/user/secUIDabc",
                    "time_ip": "3天前 · 广东",
                    "likes_text": "12",
                    "nested": False,
                }
            ],
        )
    ]
    collector.write_outputs(prefix, raw_by_video, TODAY)
    with (tmp_path / "douyin_comments_comments.csv").open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == collector.CSV_FIELDS
        rows = list(reader)
    assert rows[0]["user_id"] == "secUIDabc"
    assert rows[0]["comment_time"] == "2026-12-16"
    assert rows[0]["likes"] == "12"
    assert (tmp_path / "douyin_comments_raw_comments.jsonl").exists()
    assert (tmp_path / "douyin_comments_videos.json").exists()


def test_video_id_and_canonical_url():
    assert collector.video_id_from_url("https://www.douyin.com/video/7710220604309278003?previous_page=app_code") == "7710220604309278003"
    assert collector.canonical_video_url("123") == "https://www.douyin.com/video/123"
