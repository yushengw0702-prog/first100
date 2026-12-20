import json

import pytest

from opc_agent.normalize import normalize_input


def test_header_aliases_and_invalid_rows(tmp_path):
    csv_path = tmp_path / "comments.csv"
    csv_path.write_text(
        "用户ID,昵称,评论内容,时间,链接,属地\n"
        "u1,甲,这个软件一直闪退，求推荐替代品,2026-12-18,http://example.test/1,广东\n"
        "u2,,这个软件一直闪退，求推荐替代品,2026-12-18,http://example.test/2,\n"
        ",丙,内容,2026-12-18,http://example.test/3,\n"
        "u4,丁,,2026-12-18,http://example.test/4,\n",
        encoding="utf-8",
    )
    result = normalize_input(csv_path, tmp_path / "out")
    assert result["total_input"] == 4
    assert result["valid_input"] == 2
    assert result["invalid_input"] == 2
    assert result["invalid_reasons"]["missing_user_id"] == 1
    assert result["invalid_reasons"]["missing_content"] == 1
    assert result["column_mapping"]["content"] == "评论内容"
    rows = [
        json.loads(line)
        for line in (tmp_path / "out" / "00_normalized.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert rows[0]["user_id"] == "u1"
    assert rows[1]["nickname"] is None
    assert rows[0]["comment_time_raw"] == "2026-12-18"
    invalid = [
        json.loads(line)
        for line in (tmp_path / "out" / "00_invalid_input.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert invalid[0]["comment_id"] == "c000003"
    assert invalid[1]["reasons"] == ["missing_content"]


def test_missing_required_headers_is_an_error(tmp_path):
    csv_path = tmp_path / "bad.csv"
    csv_path.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="无法从表头识别必需字段"):
        normalize_input(csv_path, tmp_path / "out")
