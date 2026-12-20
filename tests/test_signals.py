from opc_agent.signals import build_real_score, compute_deterministic_signals


def test_promo_machine_nickname_and_cross_user_duplicate(rules):
    comments = [
        {"comment_id": "c1", "user_id": "u1", "nickname": "阿杰", "content": "这个软件用了三天就闪退，求推荐替代品"},
        {"comment_id": "c2", "user_id": "u2", "nickname": "用户123456", "content": "这个软件用了三天就闪退，求推荐替代品"},
        {"comment_id": "c3", "user_id": "u3", "nickname": "小红", "content": "加微信领取资料"},
    ]
    signals = compute_deterministic_signals(comments, rules)
    assert signals["c1"]["duplicate_text"] is True
    assert signals["c2"]["duplicate_text"] is True
    assert "c2" in signals["c1"]["duplicate_with"]
    assert signals["c2"]["machine_nickname"] is True
    assert signals["c3"]["promo_matches"]


def test_same_user_spam_uses_user_level_grouping(rules):
    content = "这个软件一直闪退，有没有靠谱的替代品推荐"
    comments = [
        {"comment_id": "c1", "user_id": "u1", "nickname": "甲", "content": content},
        {"comment_id": "c2", "user_id": "u1", "nickname": "甲", "content": content},
    ]
    signals = compute_deterministic_signals(comments, rules)
    assert signals["c1"]["duplicate_text"] is False
    assert signals["c2"]["duplicate_text"] is False
    assert signals["c1"]["same_user_spam"] is True
    assert signals["c2"]["same_user_spam"] is True
    assert signals["c1"]["same_user_group_size"] == 2


def test_real_score_penalties_and_bonuses_are_clamped_and_rendered(rules):
    comment = {"comment_id": "c1", "content": "用了三天就闪退，求推荐替代品", "pain_quote": "用了三天就闪退，求推荐替代品"}
    deterministic = {
        "promo_matches": [],
        "machine_nickname": False,
        "machine_nickname_rule": None,
        "duplicate_text": False,
        "duplicate_with": [],
        "same_user_spam": False,
        "same_user_group_size": 0,
    }
    llm = {
        "promo": False,
        "shill": False,
        "personal_detail": True,
        "context_continuation": False,
        "natural_speech": True,
    }
    result = build_real_score(comment, deterministic, llm, rules)
    assert result["real_score"] == 85
    assert "个人细节(+10)" in result["reason"]
    assert "自然口语(+5)" in result["reason"]

    deterministic["promo_matches"] = ["加微信"]
    deterministic["machine_nickname"] = True
    result = build_real_score(comment, deterministic, llm, rules)
    assert result["real_score"] == 30
    assert "引流话术(-40)" in result["reason"]
    assert "--" not in result["reason"]
    assert len(result["applied"]) == 4
