import io
import json
from pathlib import Path

from fastapi.testclient import TestClient

from opc_agent.assistant import AgentTurnError, AssistantConfig
from opc_agent.webapp import create_app

ROOT = Path(__file__).resolve().parents[1]


def _config(api_key="server-key", model="test-model"):
    return AssistantConfig(
        api_key=api_key,
        model=model,
        base_url="https://server.example/v1",
        project_root=ROOT,
        checkpoint_db=ROOT / "runs" / "test_web_checkpoints.sqlite",
    )


def test_public_config_and_static_assets_do_not_expose_server_key():
    runner_calls = []

    def fake_runner(config, message, thread_id):
        runner_calls.append((config.api_key, config.model, message, thread_id))
        return {"reply": "ok", "events": [{"kind": "assistant", "content": "ok", "tool_calls": []}]}

    client = TestClient(create_app(_config(), runner=fake_runner))
    config_response = client.get("/api/config")
    assert config_response.status_code == 200
    payload = config_response.json()
    assert payload["server_api_key_configured"] is True
    assert payload["default_model"] == "test-model"
    assert len(payload["tools"]) == 18
    assert {"generate_promo_trio", "search_platform_users"} <= {tool["name"] for tool in payload["tools"]}
    assert "server-key" not in config_response.text

    assert client.get("/").status_code == 200
    assert client.get("/assets/app.js").status_code == 200
    assert client.get("/assets/styles.css").status_code == 200

    response = client.post("/api/chat", json={"message": "hello", "thread_id": "thread-a"})
    assert response.status_code == 200
    assert response.json()["reply"] == "ok"
    assert runner_calls[-1][0] == "server-key"
    assert runner_calls[-1][2] == "hello"

    response = client.post(
        "/api/chat",
        json={
            "message": "hello with my key",
            "thread_id": "thread-b",
            "api_key": "user-key",
            "model": "user-model",
            "base_url": "https://user.example/v1",
        },
    )
    assert response.status_code == 200
    assert runner_calls[-1][0] == "user-key"
    assert runner_calls[-1][1] == "user-model"


def test_chat_requires_available_key_model_and_valid_thread_id():
    def fake_runner(config, message, thread_id):
        return {"reply": "ok", "events": []}

    no_key_client = TestClient(create_app(_config(api_key=None), runner=fake_runner))
    response = no_key_client.post("/api/chat", json={"message": "hello", "thread_id": "t1"})
    assert response.status_code == 400
    assert "API Key" in response.json()["detail"]

    client = TestClient(create_app(_config(), runner=fake_runner))
    response = client.post("/api/chat", json={"message": "hello", "thread_id": "../bad"})
    assert response.status_code == 400

    no_model = AssistantConfig(api_key="key", model=None, project_root=ROOT)
    no_model_client = TestClient(create_app(no_model, runner=fake_runner))
    response = no_model_client.post("/api/chat", json={"message": "hello", "thread_id": "t2"})
    assert response.status_code == 400
    assert "模型" in response.json()["detail"]


def test_errors_are_redacted_and_turn_errors_return_502():
    def failing_runner(config, message, thread_id):
        raise RuntimeError(f"upstream failed with key {config.api_key}")

    client = TestClient(create_app(_config(), runner=failing_runner))
    response = client.post("/api/chat", json={"message": "hello", "thread_id": "t3"})
    assert response.status_code == 500
    assert "server-key" not in response.text
    assert "***" in response.json()["detail"]

    def turn_error_runner(config, message, thread_id):
        raise AgentTurnError("工具调用轮次超过上限")

    client = TestClient(create_app(_config(), runner=turn_error_runner))
    response = client.post("/api/chat", json={"message": "hello", "thread_id": "t4"})
    assert response.status_code == 502
    assert "工具调用轮次超过上限" in response.json()["detail"]


def test_require_user_key_can_be_enforced_by_deployment(monkeypatch):
    monkeypatch.setenv("WEB_REQUIRE_USER_KEY", "true")

    def fake_runner(config, message, thread_id):
        return {"reply": "ok", "events": []}

    client = TestClient(create_app(_config(), runner=fake_runner))
    config = client.get("/api/config").json()
    assert config["server_api_key_configured"] is True
    assert config["user_api_key_required"] is True
    response = client.post("/api/chat", json={"message": "hello", "thread_id": "t1"})
    assert response.status_code == 400
    assert "请求自己提供 API Key" in response.json()["detail"]
    response = client.post(
        "/api/chat",
        json={"message": "hello", "thread_id": "t1", "api_key": "user-key"},
    )
    assert response.status_code == 200


def test_image_upload_is_served_and_attached_to_chat():
    captured = {}

    def fake_runner(config, message, thread_id):
        captured["message"] = message
        return {
            "reply": "收到产品图。",
            "events": [{"kind": "assistant", "content": "收到产品图。", "tool_calls": []}],
            "media": ["/media/promo/example.png"],
        }

    client = TestClient(create_app(_config(), runner=fake_runner))
    image_bytes = (ROOT / "data" / "sample_product.png").read_bytes()
    response = client.post(
        "/api/upload",
        files={"file": ("product.png", io.BytesIO(image_bytes), "image/png")},
    )
    assert response.status_code == 200
    uploaded = response.json()
    assert uploaded["path"].startswith("runs/media/uploads/")
    assert uploaded["url"].startswith("/media/uploads/")
    try:
        assert client.get(uploaded["url"]).status_code == 200
        chat = client.post(
            "/api/chat",
            json={
                "message": "请根据这张产品图生成宣传图",
                "thread_id": "thread-upload",
                "attachments": [uploaded["path"]],
            },
        )
        assert chat.status_code == 200
        assert captured["message"].startswith("请根据这张产品图生成宣传图")
        assert uploaded["path"] in captured["message"]
        assert chat.json()["media"] == ["/media/promo/example.png"]
    finally:
        (ROOT / uploaded["path"]).unlink(missing_ok=True)


def test_upload_rejects_non_image_content():
    client = TestClient(create_app(_config(), runner=lambda c, m, t: {"reply": "ok"}))
    response = client.post(
        "/api/upload",
        files={"file": ("fake.png", io.BytesIO(b"not an image"), "image/png")},
    )
    assert response.status_code == 400


def test_published_launch_page_is_served():
    published_dir = ROOT / "runs" / "published"
    published_dir.mkdir(parents=True, exist_ok=True)
    page = published_dir / "test-launch-page.html"
    page.write_text("<h1>published ok</h1>", encoding="utf-8")
    try:
        client = TestClient(
            create_app(_config(), runner=lambda c, m, t: {"reply": "ok"})
        )
        response = client.get("/published/test-launch-page.html")
        assert response.status_code == 200
        assert "published ok" in response.text
    finally:
        page.unlink(missing_ok=True)


def test_chat_stream_endpoint_emits_progress_and_done():
    calls = []

    def fake_stream(config, message, thread_id):
        calls.append((config.api_key, message, thread_id))
        yield {"type": "stage", "stage": "thinking", "step": 0, "label": "正在思考…"}
        yield {
            "type": "event",
            "step": 1,
            "event": {
                "kind": "assistant",
                "content": "",
                "tool_calls": [{"id": "call-1", "name": "list_project_files", "args": {"directory": "."}}],
            },
        }
        yield {
            "type": "done",
            "step": 1,
            "result": {
                "thread_id": thread_id,
                "reply": "流式完成",
                "events": [{"kind": "assistant", "content": "流式完成", "tool_calls": []}],
                "media": ["/media/promo/example.png"],
            },
        }

    client = TestClient(create_app(_config(), stream_runner=fake_stream))
    response = client.post(
        "/api/chat/stream",
        json={"message": "hello stream", "thread_id": "thread-stream"},
    )
    assert response.status_code == 200
    assert "application/x-ndjson" in response.headers["content-type"]
    lines = [json.loads(line) for line in response.text.splitlines() if line.strip()]
    kinds = [line["type"] for line in lines]
    assert kinds[0] == "start"
    assert "stage" in kinds
    assert "event" in kinds
    assert kinds[-1] == "done"
    assert lines[-1]["result"]["reply"] == "流式完成"
    assert lines[-1]["result"]["media"] == ["/media/promo/example.png"]
    assert calls == [("server-key", "hello stream", "thread-stream")]
