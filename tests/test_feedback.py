import json

import pytest

from opc_agent.feedback import compute_feedback, update_weights


def test_feedback_reports_tier_reply_rates_and_warns(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "main_list.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"user_id": "u1", "tier": "A"}),
                json.dumps({"user_id": "u2", "tier": "A"}),
                json.dumps({"user_id": "u3", "tier": "B"}),
                json.dumps({"user_id": "u4", "tier": "C"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    log = tmp_path / "outreach.csv"
    log.write_text(
        "user_id,tier,sent_at,replied,note\n"
        "u1,A,2026-12-19,1,\n"
        "u2,A,2026-12-19,0,\n"
        "u3,B,2026-12-19,1,\n"
        "u4,C,2026-12-19,0,\n",
        encoding="utf-8",
    )
    result = compute_feedback(run_dir, log)
    assert result["tiers"]["A"]["sent"] == 2
    assert result["tiers"]["A"]["reply_rate"] == 0.5
    assert result["tiers"]["B"]["reply_rate"] == 1.0
    assert result["tiers"]["C"]["reply_rate"] == 0.0
    assert any("A 档回复率不高于 B 档" in warning for warning in result["warnings"])
    assert (run_dir / "feedback_report.json").exists()


def test_update_weights_records_version_and_basis(tmp_path):
    weights_path = tmp_path / "weights.json"
    history_path = tmp_path / "weights_history.jsonl"
    weights_path.write_text(
        json.dumps(
            {
                "version": 1,
                "updated_at": "2026-12-19",
                "basis": "default",
                "weights": {"intent": 0.45, "real": 0.35, "freshness": 0.20},
                "tiers": {"A": 75, "B": 60},
            }
        ),
        encoding="utf-8",
    )
    history_path.write_text("", encoding="utf-8")
    updated = update_weights(
        weights_path,
        history_path,
        intent=0.5,
        real=0.3,
        freshness=0.2,
        basis="测试依据",
    )
    assert updated["version"] == 2
    assert updated["weights"]["intent"] == 0.5
    assert updated["basis"] == "测试依据"
    assert history_path.read_text(encoding="utf-8").strip()
    with pytest.raises(ValueError, match="权重之和必须为 1"):
        update_weights(weights_path, history_path, intent=0.9, basis="无效")
    with pytest.raises(ValueError, match="调整权重必须提供"):
        update_weights(weights_path, history_path, intent=0.5)
