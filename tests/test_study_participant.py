"""Participant API regression tests. No live model calls, network or real studies."""

import sqlite3

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDY_DIR", str(tmp_path))
    monkeypatch.setenv("DEEPSEEK_API_KEY", "local-test-only")
    from opc_agent import study

    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.execute("CREATE TABLE studies(id TEXT PRIMARY KEY, data TEXT, stamp INTEGER)")
    monkeypatch.setattr(study, "db", conn)
    monkeypatch.setattr(study, "ROOT", tmp_path)
    monkeypatch.setattr(study, "schedule", lambda d, kind: study.save(d))
    study.save(
        {
            "id": "case",
            "token": "invite",
            "status": "active",
            "results": [],
            "log": [],
            "jobs": [],
            "plan": {
                "name": "Example",
                "value": "浏览",
                "url": "",
                "reward": 0,
                "count": 2,
                "task": "完成任务",
                "goal": "验证操作",
                "questions": "1. 你怎么开始的？\n2. 哪一步最慢？",
            },
            "probe": "上次你花了多少时间？",
        }
    )
    with TestClient(study.app) as client:
        yield (
            study,
            client,
            {
                "key": "visitor-001",
                "seconds": 17,
                "outcome": "部分完成",
                "events": [],
                "answers": [{"q": "你怎么开始的？", "a": "找不到入口", "mode": "语音"}],
                "contact": "test@example.com",
            },
        )
    conn.close()


def test_interview_context_and_stop(workspace, monkeypatch):
    study, client, data = workspace
    url = "/join/invite/question"

    def follow_up(_, context):
        assert "contact" not in context
        assert context["answers"][0]["a"] == "找不到入口"
        return {"q": "你在哪儿找过？"}

    monkeypatch.setattr(study, "ask", follow_up)
    assert (
        client.post(url, json={**data, "answers": []}).json()["q"] == "你怎么开始的？"
    )
    assert client.post(url, json=data).json()["source"] == "deepseek"
    data["answers"] *= 3
    assert client.post(url, json=data).json()["source"] == "probe"
    data["answers"][-1]["a"] = "结束访谈"
    assert client.post(url, json=data).json()["q"] == ""
    assert study.get("case")["results"] == []


def test_submission_contact_quota_and_duplicates(workspace):
    study, client, data = workspace
    url = "/join/invite/submit"
    assert client.post(url, json={**data, "answers": []}).status_code == 422
    assert client.post(url, json=data).status_code == 200
    assert client.post(url, json=data).status_code == 409
    assert study.get("case")["results"][0]["contact"] == ""
    data.update(updates=True, key="visitor-002")
    assert client.post(url, json=data).status_code == 200
    assert study.get("case")["results"][1]["contact"] == data["contact"]
    assert client.get("/join/invite").status_code == 409


def test_recordings_restricted_to_management(workspace):
    study, client, data = workspace
    from opc_agent.study_participant import app as relay

    def upload(content):
        return client.post(
            "/join/invite/submit-video",
            data={"data": study.dump(data)},
            files={"video": ("demo.webm", content)},
        )

    assert upload(b"invalid").status_code == 422
    content = b"\x1aE\xdf\xa3" + bytes(50)
    assert upload(content).status_code == 200
    url = "/api/tasks/case/recordings/" + study.get("case")["results"][0]["recording"]
    assert client.get(url).content == content
    assert TestClient(relay).get(url).status_code == 404
    assert client.post("/join/bad/recognize", content=b"abc").status_code == 404
    assert client.post("/join/invite/recognize", content=b"abc").status_code == 422


def test_external_invite_redirect_is_participant_only():
    from opc_agent.study_participant import app
    from opc_agent.study_relay import invite_text

    token = "A_" * 14
    d = {"token": token, "kit": {"dm": "你好\n邀请你试用"}}
    with TestClient(app, follow_redirects=False) as guest:
        url = "/i/" + token
        r = guest.get(url)
        assert (
            r.status_code == 302
            and r.headers["location"] == "/participant.html#" + token
        )
        assert guest.get("/i/bad").status_code == 404
        assert guest.get("/api/tasks").status_code == 404
        assert guest.get("/relay.html").status_code == 404
        assert (
            invite_text(d, "https://study.example.org")
            == "你好 邀请你试用 体验链接 https://study.example.org" + url
        )


def test_dead_public_link_blocks_invitation(monkeypatch):
    from opc_agent import study_relay
    from fastapi import HTTPException
    import httpx

    monkeypatch.setattr(httpx.Client, "get", lambda *args: httpx.Response(503))
    with pytest.raises(HTTPException) as error:
        study_relay.check_public_invite({}, "https://example.org")
    assert error.value.status_code == 503


def test_report_citations_and_reviewed_actions(workspace, monkeypatch):
    study, client, data = workspace
    data.update(steps=["start", "change", "change"], again=True)
    assert client.post("/join/invite/submit", json=data).status_code == 200

    def analyze(_, context):
        row = context["evidence"][0]
        assert row["steps"] == data["steps"]
        assert "contact" not in row and "key" not in row
        assert row["answers"][0]["ref"] == "P01:1"
        return {
            "title": "入口需要确认",
            "findings": [
                {
                    "topic": "入口",
                    "claim": "入口不明确",
                    "reason": "待核实",
                    "refs": ["P01:1", "P01:9", "P04:1", "P01:1"],
                    "limit": "样本少",
                }
            ],
            "preferences": [{"label": "A", "refs": ["P01:0"]}],
            "interest": ["P99:0"],
            "barriers": [{"label": "入口", "refs": ["P01:1", "P01:1"]}],
            "recommendations": [
                {
                    "title": "验证入口",
                    "change": "调整位置",
                    "basis": "首位反馈",
                    "metrics": ["入口点击率"],
                    "refs": ["P01:1"],
                }
            ],
            "decision": "clarify",
            "action": "clarify",
            "why": "证据不足",
            "probe": "你提到不满意？",
            "unknown": "原因",
        }

    monkeypatch.setattr(study, "ask", analyze)
    study.evaluate("case", study.get("case"), {})
    report = study.get("case")["report"]
    assert report["findings"][0]["refs"] == ["P01:1"]
    assert report["barriers"][0]["ids"] == ["P01"]
    assert not report["preferences"] and not report["interest"]
    assert report["decision"] == "验证入口"
    assert report["probe"] != "你提到不满意？"
    assert study.get("case")["probe"] != report["probe"]
    question = "你如何找到入口？"
    assert client.post("/api/tasks/case/probe", json={"text": question}).is_success
    assert (
        client.post(
            "/join/invite/question", json={**data, "answers": data["answers"] * 3}
        ).json()["q"]
        == question
    )
    for text in ["先验证入口", "先验证入口", "复测入口"]:
        assert client.post("/api/tasks/case/decision", json={"text": text}).is_success
    assert len(study.get("case")["decisions"]) == 2
    monkeypatch.setattr(study, "schedule", lambda d, kind, **kwargs: study.save(d))
    d = study.get("case")
    d["version"] = "v1"
    study.save(d)
    new = client.post(
        "/api/tasks", data={"parent": "case", "text": "复测入口", "count": "10"}
    ).json()
    prior = study.get(new["id"])["previous"]
    assert prior["decision"] == "复测入口"
    assert prior["summary"] == {"n": 1, "complete": 0, "again": 1}
    assert "contact" not in str(prior)

def test_participant_page_assets_available_over_relay():
    import re

    from opc_agent.study_participant import app

    with TestClient(app) as client:
        html = client.get("/participant.html").text
        assets = re.findall(r'(?:href|src)="([a-z0-9.-]+\.(?:css|js))"', html)
        assert "participant-journey.css" in assets
        for asset in assets:
            assert client.get("/" + asset).status_code == 200, asset
        assert client.get("/app.js").status_code == 404
        assert client.get("/api/public-status").status_code == 404
