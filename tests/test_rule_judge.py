from opc_agent.rule_judge import RuleJudge


def test_rule_judge_intent_bands_and_agreement(rules):
    judge = RuleJudge(rules)
    items = [
        {"comment_id": "c1", "content": "这个软件用了三天就闪退，求推荐替代品"},
        {"comment_id": "c2", "content": "用了一个月还是没效果，是不是只能去医院了？"},
        {"comment_id": "c3", "content": "我也是"},
        {"comment_id": "c4", "content": "我也是，求推荐"},
        {"comment_id": "c5", "content": "这个产品太垃圾了"},
        {"comment_id": "c6", "content": "用了一个月还是没效果，求推荐"},
    ]
    results = {row["comment_id"]: row for row in judge.intent(items)}
    assert results["c1"]["has_specific_pain"] and results["c1"]["has_help_ask"]
    assert results["c1"]["intent_score"] == 90
    assert results["c2"]["intent_score"] == 66
    assert results["c3"]["agree_only"] is True
    assert results["c4"]["agree_only"] is False
    assert results["c4"]["has_specific_pain"] is False
    assert results["c4"]["has_help_ask"] is True
    assert results["c5"]["has_specific_pain"] is False
    assert results["c5"]["has_help_ask"] is False
    assert results["c6"]["intent_score"] == 90


def test_rule_judge_real_signals(rules):
    judge = RuleJudge(rules)
    items = [
        {"comment_id": "c1", "content": "楼上说的那个我也用过，后来一直卡顿，咋办啊"},
        {"comment_id": "c2", "content": "强烈推荐，闭眼入"},
    ]
    results = {row["comment_id"]: row for row in judge.real_signals(items)}
    assert results["c1"]["context_continuation"] is True
    assert results["c1"]["personal_detail"] is True
    assert results["c1"]["natural_speech"] is True
    assert results["c2"]["shill"] is True


def test_rule_judge_profiles_are_unknown(rules):
    judge = RuleJudge(rules)
    result = judge.profiles([{"profile_id": "p1", "content": "我是宝妈，孩子两岁"}])
    assert result[0]["gender"] == "未知"
    assert result[0]["age_group"] == "未知"
    assert result[0]["occupation"] == "未知"
