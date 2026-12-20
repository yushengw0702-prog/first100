from datetime import datetime

import pytest

from opc_agent.browser_capture import (
    canonical,
    collect,
    judge,
    normalize,
    specific_experience,
)

NOW = datetime(2026, 12, 19, 12)
DY = "https://www.douyin.com"
XHS = "https://www.xiaohongshu.com"
TEXT = "我定制了一堆，手感很好"
PLAN = {
    "name": "测试",
    "goal": "试玩",
    "exclude": "卖家",
    "audience": "玩家",
    "count": 2,
}


def post(red=True):
    return {
        "platform": "小红书" if red else "抖音",
        "url": XHS + "/explore/" + "6" * 24 + "?source=discard"
        if red
        else DY + "/search/x?aid=no&modal_id=1234567890123456789",
        "title": "解压键盘",
        "keyword": "键盘",
        "seen": 9,
        "comments": [
            {
                "name": "匿名昵称",
                "profile": "/user/profile/" + "a" * 24
                if red
                else "/user/MS4xxxxxxxxxxxxxx",
                "text": TEXT,
                "date": "昨天 12:10" if red else "2月前",
            }
        ],
    }


def chat(_system, data):
    assert "匿名昵称" not in str(data) and "/user/" not in str(data)
    return {
        "matches": [
            {"id": i, "score": 88, "quote": TEXT, "reason": "有定制经历"}
            for i in data["evidence"]
        ]
    }


def test_normalize():
    p = post()
    c = p["comments"][0]
    p["comments"] += [
        c,
        c | {"date": "2025-12-19"},
        c | {"date": "3月前"},
        c | {"profile": "//invalid"},
        c | {"text": "我是初中生我自己定制了键盘"},
        c | {"author": True},
    ]
    data = normalize([p, p, post(False)], NOW)
    x, y = data["rows"]
    assert x["date"] == "2026-12-18" and "?" not in x["url"]
    assert y["date"] == "2月前" and y["url"] == DY + "/video/1234567890123456789"
    assert data["accounts"] == 2 and data["channels"]["小红书"]["seen"] == 9


@pytest.mark.parametrize(
    "url",
    [
        XHS + ".evil.org/explore/" + "a" * 24,
        DY + "/video/1234567890123456789",
        "javascript:alert(0)",
    ],
)
def test_wrong_host(url):
    with pytest.raises(ValueError):
        canonical("小红书", url)


@pytest.mark.parametrize(
    "text",
    [
        "跟我的不一样",
        "你的好像跟我的不一样",
        "给我发个链接可以吗",
        "我想买一个自己定制",
    ],
)
def test_weak_experience(text):
    assert not specific_experience(text)


def test_quote_must_match_same_row():
    rows = normalize([post()], NOW)["rows"]
    assert len(list(judge(PLAN, rows, chat))) == 1
    bad = {
        "matches": [
            {"id": "C0", "quote": "这是伪造的评论", "score": 100},
            {"id": "C2", "quote": TEXT, "score": 100},
        ]
    }
    assert not list(judge(PLAN, rows, lambda *_: bad))


def test_persistence_and_optout():
    job = {"batch": normalize([post(), post(False)], NOW)}
    x, y = job["batch"]["rows"]
    d = {
        "leads": [
            x | {"status": "已回复", "eligibility": "已确认符合"},
            y | {"status": "拒绝联系"},
        ],
        "plan": PLAN,
        "status": "active",
        "results": [{"id": "P01"}],
    }

    def update(*_args, **fields):
        d.update(fields)

    collect("t", d, job, lambda _: d, update, chat)
    assert d["capture"]["keys"] == [x["key"]]
    assert d["leads"][0]["eligibility"] == "已确认符合"
    assert d["results"] == [{"id": "P01"}] and len(d["leads"]) == 2
