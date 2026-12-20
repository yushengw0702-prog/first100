"""The one-URL path must stay separate from study confirmation and invitations."""

import json
import sqlite3
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from opc_agent import study_media


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDY_DIR", str(tmp_path))
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-only")
    from opc_agent import study

    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.execute("CREATE TABLE studies(id TEXT PRIMARY KEY, data TEXT, stamp INTEGER)")
    monkeypatch.setattr(study, "db", conn)
    monkeypatch.setattr(study, "ROOT", tmp_path)
    monkeypatch.setattr(study.workers, "submit", lambda *args: None)
    monkeypatch.setattr(study, "running", set())

    def inspect(**kw):
        path = tmp_path / "page.png"
        Image.new("RGB", (480, 300), "#7942ff").save(path)
        return {
            "screenshots": [path],
            "title": "Test",
            "visible_text": "Create a poster",
            "interactive_elements": [{"text": "Create", "center": [0.5, 0.5]}],
        }

    def ask(_, request):
        if "images" in request:
            return {
                "brand": "Test",
                "films": [
                    {"lines": [str(i)] * 5, "focus": ["Create"] * 5} for i in range(3)
                ],
            }
        if "plan" in request:
            return {"dm": "draft", "group": "draft", "steps": [{}, {}, {}]}
        return {
            k: "Test"
            for k in study.Plan.model_fields
            if k not in ("budget", "count", "reward")
        }

    monkeypatch.setattr(study, "inspect_product_url", inspect)
    monkeypatch.setattr(study.promo_capture, "capture", lambda *args: None)
    monkeypatch.setattr(study, "ask", ask)
    with TestClient(study.app) as client:
        yield study, client
    conn.close()


def test_one_url_renders_before_recruitment(workspace, monkeypatch):
    study, client = workspace
    calls = []

    def fake_render(folder, board, paths, progress):
        calls.append(board)
        assert board["films"][1]["points"][1] == [0.5, 0.5]
        stage = folder / "stage"
        stage.mkdir()
        study_media.prepare(stage, board, paths)
        for i in range(1, 4):
            for ext in ("mp4", "jpg", "srt"):
                (stage / f"promo-{i}.{ext}").write_bytes(b"example")
        return study_media.package(stage, folder)

    monkeypatch.setattr(study_media, "render", fake_render)
    uid = client.post("/api/tasks", data={"text": "example.org"}).json()["id"]
    study.worker(uid)
    task = study.get(uid)
    assert task["status"] == "draft" and not task["jobs"] and not task.get("kit")
    assert task["url"] == "https://example.org"
    assert len(task["promos"]["films"]) == 3
    base = f"/files/{uid}/promos/{task['promos']['batch']}/"
    assert (
        client.get(base + "promo-3.mp4", headers={"Range": "bytes=0-2"}).content
        == b"exa"
    )
    assert client.get(base + "project.json").status_code == 404
    assert client.get(base + "promo-4.mp4").status_code == 404
    folder = study.ROOT / uid / ("promos-" + task["promos"]["batch"])
    with ZipFile(folder / "videos.zip") as z:
        assert len(z.namelist()) == 9
    with ZipFile(folder / "project.zip") as z:
        assert "render_trio.py" in z.namelist()
        assert len(json.loads(z.read("project.json"))["films"]) == 3
    monkeypatch.setitem(study.actions, "discover", lambda *args: None)
    assert (
        client.post(f"/api/tasks/{uid}/confirm", json=task["plan"]).status_code == 200
    )
    study.worker(uid)
    assert study.get(uid)["kit"]["dm"] == "draft"
    assert len(calls) == 1
    monkeypatch.setattr(study_media, "render", lambda *args: 1 / 0)
    client.post(f"/api/tasks/{uid}/promo", json={})
    study.worker(uid)
    assert study.get(uid)["failed"]["kind"] == "promo"
    assert study.get(uid)["promos"] == task["promos"]


def test_malformed_script_is_not_rendered():
    with pytest.raises(ValueError):
        study_media.storyboard(lambda *_: {"films": [{}]}, {}, "", "", "", [], {})


def test_legacy_browser_batch_is_bound_to_task_after_recruitment(
    workspace, monkeypatch
):
    study, client = workspace
    uid = client.post("/api/tasks", data={"text": "只写脚本 example.org"}).json()["id"]
    study.worker(uid)
    root = f"/api/tasks/{uid}"
    plan = study.get(uid)["plan"]
    session = {"id": "c" * 36, "words": ["Test"]}
    response = client.post(root + "/confirm", json=plan | {"browser": session})
    assert response.status_code == 200
    assert [j["kind"] for j in response.json()["jobs"]] == ["media"]
    assert "browser" not in response.json()
    d = study.get(uid)
    d["recruit_started"] = True
    study.begin_browser(d, session)
    study.save(d)
    progress = {"id": session["id"], "note": "正在读取"}
    assert (
        client.post(root + "/browser", json=progress | {"id": "d" * 36}).status_code
        == 409
    )
    assert client.post(root + "/browser", json=progress).is_success
    comment = {
        "date": "昨天",
        "profile": "/user/profile/" + "d" * 24,
        "text": "我亲自用过，手感很舒服",
        "name": "测试账号",
    }
    post = {
        "platform": "小红书",
        "title": "测试",
        "keyword": "Test",
        "url": "https://www.xiaohongshu.com/explore/" + "b" * 24,
        "comments": [comment],
    }
    returned = progress | {"posts": [post], "done": True}
    assert client.post(root + "/browser", json=returned).json()["ok"]
    assert client.post(root + "/browser", json=returned).status_code == 409
    assert [j["kind"] for j in study.get(uid)["jobs"]] == [
        "media",
        "capture",
    ]
    for action in ("media", "discover"):
        monkeypatch.setitem(study.actions, action, lambda *args: None)
    monkeypatch.setattr(
        study,
        "ask",
        lambda *_: {"matches": [{"id": "C0", "quote": "手感很舒服", "score": 92}]},
    )
    study.worker(uid)
    result = study.get(uid)
    assert result["browser"]["state"] == "done"
    assert result["capture"]["channels"]["抖音"]["seen"] == 0
    assert result["capture"]["accounts"] == len(result["leads"]) == 1
    assert result["leads"][0]["status"] == "待复核"
    assert not result["results"]
    assert client.post(root + "/start-browser", json=session).status_code == 409
    study.begin_browser(result, {"id": "e" * 36, "words": ["Test"]})
    study.save(result)
    assert client.post(root + "/pause", json={}).is_success
    assert (
        client.post(root + "/browser", json=returned | {"id": "e" * 36}).status_code
        == 409
    )
    assert len(study.get(uid)["leads"]) == 1


def test_product_retest_uses_only_confirmed_search_history(workspace):
    study, _ = workspace
    url = "https://example.org/app"
    data = {
        "id": "first",
        "plan": {"url": url},
        "capture": {"keys": ["one", "two"], "source": "browser"},
        "leads": [{"key": key, "keyword": "解压键盘"} for key in ["one", "two"]],
    }
    study.save(data)
    assert study.proven_term("second", url + "/", "其他词") == "解压键盘"
    assert not study.proven_term("second", url, "其他词，解压键盘")
    assert not study.proven_term("second", url + "2", "其他词")
    data["capture_history"] = [data["capture"]]
    data["capture"] = {"keys": [], "source": "browser"}
    study.save(data)
    assert study.proven_term("second", url, "其他词") == "解压键盘"
    data["leads"][1]["status"] = "拒绝联系"
    study.save(data)
    assert not study.proven_term("second", url, "其他词")


def test_live_edits_are_contiguous_and_traceable(workspace, monkeypatch):
    study, client = workspace
    operations = ["type", "style", "browse", "choose", "generate", "result"]

    def capture(tmp, url, name, ask, notify):
        from pathlib import Path

        path = Path(tmp) / "capture.mp4"
        path.write_bytes(b"demo-captured")
        return {
            "path": path,
            "status": "已录制测试",
            "clips": [
                {
                    "kind": k,
                    "label": k,
                    "first": i * 60,
                    "frames": 60,
                    "point": [0.5, 0.5],
                }
                for i, k in enumerate(operations)
            ],
        }

    original = study.ask

    def ask(instruction, request):
        if "timelines" in request:
            assert (
                request["timelines"][1][0] == "type"
                and request["timelines"][1][-1] == "result"
            )
            return {
                "brand": "demo",
                "films": [{"lines": [f"{i}-{j}" for j in range(5)]} for i in range(3)],
            }
        return original(instruction, request)

    def render(folder, board, paths, progress):
        stage = folder / "run"
        stage.mkdir()
        study_media.prepare(stage, board, paths)
        for i in range(1, 4):
            for ext in ("mp4", "srt", "jpg"):
                (stage / f"promo-{i}.{ext}").write_bytes(b"demo")
        return study_media.package(stage, folder)

    monkeypatch.setattr(study.promo_capture, "capture", capture)
    monkeypatch.setattr(study, "ask", ask)
    monkeypatch.setattr(study_media, "render", render)
    uid = client.post("/api/tasks", data={"text": "https://example.org"}).json()["id"]
    study.worker(uid)
    group = study.get(uid)["promos"]
    assert group["clips"] == 6 and group["recording"]
    base = f"/files/{uid}/promos/{group['batch']}/"
    assert client.get(base + "capture.mp4").content == b"demo-captured"
    folder = study.ROOT / uid / ("promos-" + group["batch"])
    with ZipFile(folder / "project.zip") as archive:
        assert archive.read("capture.mp4") == b"demo-captured"
        project = json.loads(archive.read("project.json"))
        assert project["images"] == ["source-0.jpg"]
        assert archive.read("source-0.jpg")
        assert [f["mode"] for f in project["films"]] == ["motion", "live", "motion"]
        assert len({tuple(f["marks"]) for f in project["films"]}) == 3
        for film in project["films"]:
            cursor = 0
            for cut in film["cuts"]:
                assert (
                    cut["start"] == cursor < cut["end"] <= film["marks"][cut["cue"] + 1]
                )
                cursor = cut["end"]
            assert cursor == 450
    monkeypatch.setattr(study.promo_capture, "capture", lambda *args: None)
    client.post(f"/api/tasks/{uid}/promo", json={})
    study.worker(uid)
    assert study.get(uid)["promos"] == group
    assert client.post(f"/api/tasks/{uid}/recut", json={}).is_success
    study.worker(uid)
    assert study.get(uid)["promos"]["batch"] != group["batch"]
    assert study.get(uid)["promos"]["clips"] == 6


def test_screenplay_restricts_model_choices():
    from opc_agent.promo_capture import UNSAFE, PROMPTS, screenplay

    def ask(*args):
        return {"buttons": ["Delete", "Preview", "Preview", "Buy"], "prompt": 1}

    actions, example = screenplay(ask, "demo", {"Preview": True}, True)
    assert actions == ["Preview"] and example == PROMPTS[1]
    assert all(UNSAFE.search(x) for x in ("Pay", "Delete", "Sign in", "提交", "授权"))


def test_adaptive_empty_then_interest_then_exact_quota(workspace, monkeypatch):
    study, client = workspace
    uid = client.post("/api/tasks", data={"text": "只写脚本 example.org"}).json()["id"]
    study.worker(uid)
    root = f"/api/tasks/{uid}"
    session = {"id": "f" * 36, "adaptive": True, "words": ["键盘", "按键玩具", "键帽"]}
    plan = study.get(uid)["plan"] | {"count": 2, "browser": session}
    assert client.post(root + "/confirm", json=plan).is_success
    assert [j["kind"] for j in study.get(uid)["jobs"]] == ["media"]
    d = study.get(uid)
    assert "browser" not in d
    study.begin_browser(d, session)
    study.save(d)
    calls = []

    def fake(_, data):
        if "history" in data:
            calls.append(data["remaining"])
            return {"word": "键盘", "reason": "重复的建议应被丢弃"}
        return {
            "matches": [
                {"id": k, "score": 70, "topic": "按键玩具", "reason": "询价"}
                for k in data["comments"]
            ]
            + [{"id": 99, "score": 100}]
        }

    monkeypatch.setattr(study, "ask", fake)

    def send(step, keyword, accounts):
        posts = (
            [
                {
                    "platform": "小红书",
                    "keyword": keyword,
                    "title": "按键玩具体验",
                    "url": "https://www.xiaohongshu.com/explore/" + "1" * 24,
                    "comments": [
                        {
                            "name": "用户",
                            "text": "求链接",
                            "date": "昨天",
                            "profile": "/user/profile/" + k * 24,
                        }
                        for k in accounts
                    ],
                }
            ]
            if accounts
            else []
        )
        return client.post(
            root + "/browser",
            json={"id": session["id"], "round": step, "done": True, "posts": posts},
        )

    assert send(1, "键盘", "").json()["next"] == {
        "round": 2,
        "word": "按键玩具",
        "limit": 3,
    }
    assert send(1, "键盘", "").status_code == 409
    assert send(2, "按键玩具", "aa").json()["next"]["word"] == "键帽"
    assert "next" not in send(3, "键帽", "abc").json()
    assert calls == [2, 1]
    d = study.get(uid)
    assert d["browser"]["state"] == "done"
    assert [r["added"] for r in d["browser"]["rounds"]] == [0, 1, 1]
    assert len({r["profile"] for r in d["leads"]}) == 2
    assert all(r["quote"] == "求链接" and r["status"] == "待复核" for r in d["leads"])


def test_both_blocked_terminate(workspace, monkeypatch):
    study, client = workspace
    uid = client.post("/api/tasks", data={"text": "只写脚本 example.org"}).json()["id"]
    study.worker(uid)
    root = f"/api/tasks/{uid}"
    session = {"id": "b" * 36, "adaptive": True, "words": ["键盘"]}
    assert client.post(
        root + "/confirm", json=study.get(uid)["plan"] | {"browser": session}
    ).is_success
    d = study.get(uid)
    assert "browser" not in d
    study.begin_browser(d, session)
    study.save(d)
    r = client.post(
        root + "/browser",
        json={
            "id": session["id"],
            "round": 1,
            "done": True,
            "blocked": ["抖音", "小红书"],
            "posts": [],
        },
    )
    assert r.json() == {"ok": True}
    assert "验证" in study.get(uid)["browser"]["note"]


def test_single_use_background_relay_and_explicit_outreach(workspace, monkeypatch):
    study, client = workspace
    uid = client.post("/api/tasks", data={"text": "只写脚本 example.org"}).json()["id"]
    study.worker(uid)
    root = f"/api/tasks/{uid}"
    origin = "http://127.0.0.1:8788"
    headers = {"origin": origin, "x-first100-action": "1"}
    opened = []
    monkeypatch.setattr(
        study.subprocess, "run", lambda command, **kw: opened.append(command)
    )
    monkeypatch.setattr(study, "PUBLIC", "")
    with type(client)(study.app, base_url=origin) as local:

        def post(action, **body):
            return local.post(root + "/" + action, headers=headers, json=body)

        def relay(action, ticket, **body):
            return local.post(
                "/api/relay",
                headers=headers,
                json=dict(action=action, ticket=ticket, **body),
            )

        d = post("confirm", **(study.get(uid)["plan"] | {"count": 2})).json()
        assert not d["recruit_started"] and not opened and "browser" not in d
        assert post("start-recruit", rev=d["rev"]).status_code == 409
        d.update(jobs=[], kit=dict(dm="test invite"), promos=dict(batch="ok"))
        study.save(d)
        assert post("discover").status_code == 409
        assert post("start-outreach").status_code == 409
        assert local.post(root + "/start-recruit", json={}).status_code == 403
        assert post("start-recruit", rev=d["rev"] - 1).status_code == 409
        assert not opened
        d = post("start-recruit", rev=d["rev"]).json()
        assert post("start-recruit", rev=d["rev"]).status_code == 409
        assert len(opened) == 1 and opened[0][:4] == [
            "/usr/bin/open",
            "-g",
            "-b",
            "com.tabbit-ai.Tabbit",
        ]
        ticket = opened[0][-1].split("#")[1]
        assert ticket not in json.dumps(d)
        job = relay("claim", ticket).json()
        assert job["kind"] == "browser" and job["words"] == ["Test"]
        assert relay("claim", ticket).status_code == 409
        assert relay("next", ticket).status_code == 409
        d = study.get(uid)
        d["browser"].update(state="done")
        d["leads"] = [
            dict(
                key=k,
                name=k,
                captured="today",
                status="待复核",
                platform="抖音",
                profile="https://www.douyin.com/user/" + k * 15,
            )
            for k in ("a", "b")
        ]
        study.save(d)
        assert len(opened) == 1
        body = dict(rev=d["rev"], keys=["a", "b"], message="test invite")
        with monkeypatch.context() as patch:
            patch.setattr(study.public_access, "auto", True)
            patch.setattr(study.public_access, "url", "")
            assert post("start-outreach", **body).status_code == 503
            patch.setattr(study.public_access, "url", "https://first.example.org")
            patch.setattr(
                study.study_relay, "check_public_invite",
                lambda *_: setattr(study.public_access, "url", "https://second.example.org"),
            )
            assert post("start-outreach", **body).status_code == 409
            assert len(opened) == 1
            assert not study.get(uid).get("outreach")
        assert post("start-outreach", **(body | {"keys": ["bogus"]})).status_code == 409
        assert (
            post("start-outreach", **(body | {"message": "changed"})).status_code == 409
        )
        assert post("start-outreach", **body).is_success
        assert post("start-outreach", **body).status_code == 409
        assert len(opened) == 2
        secret = relay("claim", opened[-1][-1].split("#")[1]).json()["ticket"]
        assert relay("next", secret).json()["key"] == "a"
        assert relay("permit", secret, key="b").status_code == 409
        assert relay("permit", secret, key="a").is_success
        assert relay("permit", secret, key="a").status_code == 409
        assert not relay("receipt", secret, key="a", sent=True).json()["done"]
        assert relay("next", secret).json()["key"] == "b"
        assert relay("receipt", secret, key="b", sent=False).json()["done"]
        assert relay("next", secret).status_code == 409
        d = study.get(uid)
        assert d["outreach"]["sent"] == 1
        assert [r["status"] for r in d["leads"]] == ["已邀请", "待复核"]


def test_topic_must_exist_in_same_post_or_comment():
    from opc_agent.adaptive import review

    rows = [
        {"post": "作图教程", "text": "求链接"},
        {"post": "会员订阅", "text": "请问价格"},
    ]
    plan = {"name": "Test", "audience": "绘图", "exclude": "广告"}

    def ask(_, data):
        return {
            "matches": [
                {"id": k, "score": 65, "topic": "作图"} for k in data["comments"]
            ]
        }

    assert [r["quote"] for r in review(plan, rows, ask)] == ["求链接"]


def test_optional_intake_survives_save_and_confirm(workspace, monkeypatch):
    study, client = workspace
    initial_ask = study.ask
    groups = [
        {"name": name, "screen": "每周阅读", "focus": "摘录网页", "frequency": "中频"}
        for name in ["学生", "教师", "研究员"]
    ]
    monkeypatch.setattr(
        study,
        "ask",
        lambda *args: initial_ask(*args)
        | {"category": "知识工具", "days": 7, "groups": groups, "renew": False, "bindCard": None},
    )
    monkeypatch.setitem(study.actions, "promo", lambda *args: None)
    uid = client.post("/api/tasks", data={"text": "example.org"}).json()["id"]
    study.worker(uid)
    root = "/api/tasks/" + uid
    plan = client.get(root).json()["plan"]
    assert plan["intake"]["bindCard"] is None
    assert plan["intake"]["renew"] is False
    assert len(plan["intake"]["groups"]) == 3
    plan["intake"]["groups"][0]["role"] = "应届毕业生"
    art = {"logo": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="}
    assert client.post(root + "/save", json=plan | {"art": art}).is_success
    saved = client.get(root).json()
    assert saved["art"] == art and "art" not in saved["plan"]
    assert saved["plan"]["intake"]["groups"][0]["role"] == "应届毕业生"
    assert client.post(root + "/confirm", json=plan).is_success
    confirmed = study.get(uid)
    assert not confirmed["recruit_started"]
    assert confirmed["jobs"] == [{"kind": "media"}]


def test_bad_optional_fields_do_not_block_design(workspace):
    study, _ = workspace
    intake = study.suggested_intake(
        {"category": "阅读", "days": "一周", "groups": "未知", "renew": "不清楚"}
    )
    assert intake.category == "阅读" and not intake.groups
    assert intake.days is None and intake.renew is None
