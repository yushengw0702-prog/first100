"""购买意愿通道测试：纯购买评论进主池、弱购买进备选、引用未接地归零、旧数据兼容。"""

from datetime import date

import pytest

from opc_agent.llm_judge import INTENT_INSTRUCTIONS, JUDGE_PROMPT_VERSION
from opc_agent.models import IntentItem
from opc_agent.outputs import read_jsonl
from opc_agent.pipeline import _normalize_intent_result, run_screening
from opc_agent.rule_judge import RuleJudge


def test_intent_item_defaults_keep_legacy_compatible():
    legacy = IntentItem(
        comment_id="c1",
        has_specific_pain=False,
        has_help_ask=False,
        agree_only=True,
        intent_score=0,
        pain_quote="",
    )
    assert legacy.purchase_intent_score == 0
    assert legacy.purchase_quote == ""


def test_normalize_purchase_grounding():
    content = "这保温杯怎么买？求链接多少钱一个"
    grounded = _normalize_intent_result(
        {
            "has_specific_pain": False,
            "has_help_ask": False,
            "agree_only": False,
            "intent_score": 0,
            "pain_quote": "",
            "purchase_intent_score": 85,
            "purchase_quote": "怎么买",
        },
        content,
    )
    assert grounded["purchase_intent_score"] == 85
    assert grounded["purchase_quote"] == "怎么买"
    assert grounded["pain_help_intent_score"] == 0

    ungrounded = _normalize_intent_result(
        {
            "has_specific_pain": False,
            "has_help_ask": False,
            "agree_only": False,
            "intent_score": 0,
            "pain_quote": "",
            "purchase_intent_score": 85,
            "purchase_quote": "这句话不在原文里",
        },
        content,
    )
    assert ungrounded["purchase_intent_score"] == 0
    assert ungrounded["purchase_quote"] == ""

    no_quote = _normalize_intent_result(
        {
            "has_specific_pain": False,
            "has_help_ask": False,
            "agree_only": False,
            "intent_score": 0,
            "pain_quote": "",
            "purchase_intent_score": 80,
            "purchase_quote": "",
        },
        content,
    )
    assert no_quote["purchase_intent_score"] == 0


def test_normalize_legacy_result_without_purchase_fields():
    result = _normalize_intent_result(
        {
            "has_specific_pain": True,
            "has_help_ask": True,
            "agree_only": False,
            "intent_score": 90,
            "pain_quote": "闪退",
        },
        "用了三天就闪退，求推荐替代品",
    )
    assert result["purchase_intent_score"] == 0
    assert result["pain_help_intent_score"] == 90
    assert result["intent_score"] == 90


def test_normalize_purchase_out_of_range_raises():
    with pytest.raises(RuntimeError):
        _normalize_intent_result(
            {"intent_score": 0, "purchase_intent_score": 150, "purchase_quote": "怎么买"},
            "怎么买",
        )


def test_llm_prompt_has_purchase_channel():
    assert JUDGE_PROMPT_VERSION == "2026-12-19.3"
    assert "purchase_intent_score" in INTENT_INSTRUCTIONS
    assert "怎么买" in INTENT_INSTRUCTIONS
    assert "求推荐”本身不算购买意愿" in INTENT_INSTRUCTIONS


def test_rule_judge_purchase_tiers(rules):
    judge = RuleJudge(rules)
    items = [
        {"comment_id": "p1", "content": "这保温杯怎么买？求链接多少钱一个，我想直接下单"},
        {"comment_id": "p2", "content": "可以入手吗？想买一个"},
        {"comment_id": "p3", "content": "有点想买，但再看看"},
        {"comment_id": "p4", "content": "求推荐好用的保温杯"},
        {"comment_id": "p5", "content": "用了三天就闪退，求推荐替代品"},
    ]
    results = {row["comment_id"]: row for row in judge.intent(items)}
    assert results["p1"]["purchase_intent_score"] >= 85
    assert results["p1"]["purchase_quote"] in items[0]["content"]
    assert results["p1"]["intent_score"] == 0  # 纯购买：痛点分仍为 0，由流水线取较高者
    assert 70 <= results["p2"]["purchase_intent_score"] <= 84
    assert 55 <= results["p3"]["purchase_intent_score"] <= 69
    assert results["p4"]["purchase_intent_score"] == 0
    assert results["p5"]["intent_score"] == 90  # 痛点通道不受购买通道影响
    assert results["p5"]["purchase_intent_score"] == 0


def _write_demo_csv(tmp_path):
    path = tmp_path / "purchase_demo.csv"
    lines = [
        "user_id,nickname,content,comment_time,source_url,ip_location",
        "sec_uid_u1,小明同学,这保温杯怎么买？求链接多少钱一个，我想直接下单,2026-12-18,https://www.douyin.com/video/7710220604309278003,浙江",
        "sec_uid_u2,阿珍,哪里能买到正版的，求个购买方式,2026-12-17,https://www.douyin.com/video/771006,广东",
        "sec_uid_u3,老王,用了两周就漏水了，盖子总是拧不紧，有没有好用的保温杯推荐,2026-12-18,https://www.douyin.com/video/771006,江苏",
        "sec_uid_u4,路人甲,同求，蹲一个好用的,2026-12-19,https://www.douyin.com/video/771006,北京",
        "sec_uid_u5,优惠专员,加微信私聊进群，点链接下单便宜一半,2026-12-19,https://www.douyin.com/video/771006,上海",
        "sec_uid_u6,静静,感觉一般般吧,2026-12-16,https://www.douyin.com/video/771006,四川",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_purchase_only_comments_reach_main_pool(rules, weights, tmp_path):
    judge = RuleJudge(rules)
    out_dir = tmp_path / "run"
    result = run_screening(
        input_path=_write_demo_csv(tmp_path),
        out_dir=out_dir,
        judge=judge,
        rules=rules,
        weights=weights,
        mode="offline",
        batch_size=50,
        today=date(2026, 12, 19),
    )
    assert {row["user_id"] for row in read_jsonl(out_dir / "04_users.jsonl")} == {
        "sec_uid_u1",
        "sec_uid_u2",
        "sec_uid_u3",
    }
    main_rows = {row["user_id"]: row for row in read_jsonl(out_dir / "02_intent_main.jsonl")}
    assert main_rows["sec_uid_u1"]["intent_channel"] == "purchase_intent"
    assert main_rows["sec_uid_u1"]["effective_intent_score"] >= 70
    assert main_rows["sec_uid_u1"]["purchase_quote"]
    assert main_rows["sec_uid_u2"]["intent_channel"] == "purchase_intent"
    assert main_rows["sec_uid_u3"]["intent_channel"] == "pain_help"

    backup_rows = read_jsonl(out_dir / "02_intent_backup.jsonl")
    assert {row["user_id"] for row in backup_rows} == {"sec_uid_u4"}
    drop_rows = read_jsonl(out_dir / "02_intent_drop.jsonl")
    assert {row["user_id"] for row in drop_rows} == {"sec_uid_u5", "sec_uid_u6"}
