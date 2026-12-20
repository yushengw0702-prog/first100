import csv
import json
from datetime import date
from pathlib import Path

from opc_agent.outputs import read_jsonl
from opc_agent.pipeline import run_screening
from opc_agent.rule_judge import RuleJudge


def _csv_rows(path: Path):
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def test_offline_screening_sample(rules, weights, sample_csv, tmp_path):
    judge = RuleJudge(rules)
    out_dir = tmp_path / "run"
    result = run_screening(
        input_path=sample_csv,
        out_dir=out_dir,
        judge=judge,
        rules=rules,
        weights=weights,
        mode="offline",
        batch_size=50,
        today=date(2026, 12, 19),
    )
    assert result["main_rows"] == 16
    assert result["backup_comments"] == 3
    funnel = json.loads((out_dir / "funnel.json").read_text(encoding="utf-8"))
    assert funnel["summary"] == {
        "total": 35,
        "normalized_valid": 33,
        "after_time_filter": 29,
        "after_intent_gate": 19,
        "after_real_filter": 18,
        "after_dedupe_users": 16,
    }
    assert funnel["tiers"] == {"A": 13, "B": 2, "C": 1}
    assert funnel["time_filter"]["drop_reasons"] == {
        "older_than_max_age": 1,
        "missing_time": 1,
        "unparseable_time": 1,
        "future_date": 1,
    }

    with (out_dir / "main_list.csv").open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == (
            "user_id、昵称、评论原文、评论日期、来源链接、意愿分、真人分、新鲜度、综合分、档位、性别、年龄段、职业、IP 属地、判定理由"
        ).split("、")
        main_rows = list(reader)
    assert len(main_rows) == 16
    scores = [float(row["综合分"]) for row in main_rows]
    assert scores == sorted(scores, reverse=True)
    by_user = {row["user_id"]: row for row in main_rows}
    assert by_user["u008"]["档位"] == "A"
    assert by_user["u011"]["档位"] == "B"
    assert by_user["u031"]["档位"] == "C"
    assert "重复文案(-30)" in by_user["u018"]["判定理由"]
    assert "--" not in by_user["u018"]["判定理由"]
    assert "机器昵称(-15)" in by_user["u019"]["判定理由"]
    assert "u009" in by_user
    assert "u016" in by_user
    assert "u020" not in by_user

    backup_rows = _csv_rows(out_dir / "backup_pool.csv")
    assert {row["user_id"] for row in backup_rows} == {"u003", "u004", "u013"}
    assert list(backup_rows[0].keys()) == ["user_id", "昵称", "评论原文", "评论日期"]

    real_drop = read_jsonl(out_dir / "03_real_drop.jsonl")
    assert {row["user_id"] for row in real_drop} == {"u020"}
    dedupe_drop = read_jsonl(out_dir / "04_dedupe_drop.jsonl")
    assert {row["user_id"] for row in dedupe_drop} == {"u009", "u016"}

    invalid = read_jsonl(out_dir / "00_invalid_input.jsonl")
    time_drop = read_jsonl(out_dir / "01_time_drop.jsonl")
    intent_drop = read_jsonl(out_dir / "02_intent_drop.jsonl")
    assert len(invalid) == 2
    assert len(time_drop) == 4
    assert len(intent_drop) == 7
    assert len(read_jsonl(out_dir / "02_intent_backup.jsonl")) == 3
    assert len(real_drop) == 1
    assert len(dedupe_drop) == 2
    assert len(invalid) + len(time_drop) + len(intent_drop) + 3 + len(real_drop) + len(dedupe_drop) + 16 == 35

    review_rows = _csv_rows(out_dir / "review_list.csv")
    assert {row["user_id"] for row in review_rows} == {
        row["user_id"] for row in main_rows if row["档位"] == "A"
    }
    assert "复核状态" in review_rows[0]
    assert "复核备注" in review_rows[0]
    report = (out_dir / "report.md").read_text(encoding="utf-8")
    assert "评论线索筛选报告" in report
    assert "有效用户（去重后）仅 16 个" in report
    assert (out_dir / "run_meta.json").exists()
    assert (out_dir / "config_snapshot.json").exists()


def test_resume_and_planned_user_review_list(rules, weights, sample_csv, tmp_path):
    judge = RuleJudge(rules)
    out_dir = tmp_path / "run"
    first = run_screening(
        sample_csv,
        out_dir,
        judge,
        rules,
        weights,
        mode="offline",
        today=date(2026, 12, 19),
    )
    assert first["main_rows"] == 16
    second = run_screening(
        sample_csv,
        out_dir,
        judge,
        rules,
        weights,
        mode="offline",
        today=date(2026, 12, 19),
        resume=True,
        planned_user_ids={"u011"},
    )
    assert second["main_rows"] == 16
    review_rows = _csv_rows(out_dir / "review_list.csv")
    review_users = {row["user_id"] for row in review_rows}
    assert "u011" in review_users
    main_rows = _csv_rows(out_dir / "main_list.csv")
    assert {row["user_id"] for row in main_rows if row["档位"] == "A"} <= review_users
