import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from langchain_core.tools import ToolException

from opc_agent.assistant import AssistantConfig, build_tools
from opc_agent.promo import PromoError
from opc_agent.social_search import SocialSearchError
from opc_agent.social_users import SocialUsersError
from opc_agent.webapp import create_app

ROOT = Path(__file__).resolve().parents[1]


def _project(tmp_path: Path) -> Path:
    project = tmp_path / "project"
    (project / "data").mkdir(parents=True)
    (project / "runs").mkdir(parents=True)
    shutil.copy(ROOT / "data" / "sample_product.png", project / "data" / "sample_product.png")
    return project


def _channel_config(project: Path | None = None) -> AssistantConfig:
    return AssistantConfig(
        api_key="main-key",
        model="main-model",
        base_url="https://main.example/v1",
        image_api_key="image-key",
        image_model="image-model",
        image_base_url="https://image.example/v1",
        search_api_key="search-key",
        search_model="search-model",
        search_base_url="https://search.example/v1",
        project_root=project or ROOT,
        checkpoint_db=(project or ROOT) / "runs" / "test_api_channels.sqlite",
    )


def test_from_env_reads_separate_image_and_search_credentials(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "main-key")
    monkeypatch.setenv("OPENAI_MODEL", "main-model")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://main.example/v1")
    monkeypatch.setenv("IMAGE_API_KEY", "image-key")
    monkeypatch.setenv("IMAGE_MODEL", "image-model")
    monkeypatch.setenv("IMAGE_BASE_URL", "https://image.example/v1")
    monkeypatch.setenv("SEARCH_API_KEY", "search-key")
    monkeypatch.setenv("SEARCH_MODEL", "search-model")
    monkeypatch.setenv("SEARCH_BASE_URL", "https://search.example/v1")

    config = AssistantConfig.from_env()

    assert config.api_key == "main-key"
    assert config.image_api_key == "image-key"
    assert config.search_api_key == "search-key"
    assert config.image_generation_settings() == (
        "image-key",
        "image-model",
        "https://image.example/v1",
    )
    assert config.search_settings() == ("search-key", "search-model", "https://search.example/v1")


def test_channel_settings_fall_back_to_general_config_field_by_field():
    config = AssistantConfig(api_key="main-key", model="main-model", base_url="https://main.example/v1")
    assert config.image_generation_settings() == ("main-key", "main-model", "https://main.example/v1")
    assert config.search_settings() == ("main-key", "main-model", "https://main.example/v1")

    only_model = AssistantConfig(
        api_key="main-key",
        model="main-model",
        base_url="https://main.example/v1",
        image_model="image-model",
    )
    assert only_model.image_generation_settings() == ("main-key", "image-model", "https://main.example/v1")


def test_public_config_does_not_leak_channel_keys_and_exposes_flags():
    client = TestClient(create_app(_channel_config(), runner=lambda c, m, t: {"reply": "ok"}))
    response = client.get("/api/config")
    payload = response.json()
    assert payload["default_image_model"] == "image-model"
    assert payload["default_image_base_url"] == "https://image.example/v1"
    assert payload["image_api_key_configured"] is True
    assert payload["default_search_model"] == "search-model"
    assert payload["default_search_base_url"] == "https://search.example/v1"
    assert payload["search_api_key_configured"] is True
    assert "image-key" not in response.text
    assert "search-key" not in response.text


def test_chat_request_passes_separate_channel_overrides_to_config():
    captured = []

    def fake_runner(config, message, thread_id):
        captured.append(config)
        return {"reply": "ok", "events": []}

    client = TestClient(create_app(_channel_config(), runner=fake_runner))
    response = client.post(
        "/api/chat",
        json={
            "message": "hello",
            "thread_id": "thread-channel",
            "api_key": "user-main-key",
            "model": "user-main-model",
            "base_url": "https://user-main.example/v1",
            "image_api_key": "user-image-key",
            "image_model": "user-image-model",
            "image_base_url": "https://user-image.example/v1",
            "search_api_key": "user-search-key",
            "search_model": "user-search-model",
            "search_base_url": "https://user-search.example/v1",
        },
    )
    assert response.status_code == 200
    effective = captured[-1]
    assert effective.api_key == "user-main-key"
    assert effective.image_api_key == "user-image-key"
    assert effective.image_model == "user-image-model"
    assert effective.image_base_url == "https://user-image.example/v1"
    assert effective.search_api_key == "user-search-key"
    assert effective.search_model == "user-search-model"
    assert effective.search_base_url == "https://user-search.example/v1"
    assert effective.image_generation_settings()[0] == "user-image-key"
    assert effective.search_settings()[0] == "user-search-key"


def test_image_tools_use_image_channel_credentials(tmp_path, monkeypatch):
    project = _project(tmp_path)
    config = _channel_config(project)
    tools = {tool.name: tool for tool in build_tools(config)}
    seen = {}

    def fake_promo_images(**kwargs):
        seen.update(kwargs)
        raise PromoError("stop after capture")

    monkeypatch.setattr("opc_agent.assistant.generate_promo_images", fake_promo_images)
    with pytest.raises(ToolException):
        tools["generate_promo_image"].invoke(
            {
                "image_path": "data/sample_product.png",
                "product_name": "测试产品",
                "product_info": "测试产品信息",
                "mode": "offline",
            }
        )
    assert seen["api_key"] == "image-key"
    assert seen["model"] == "image-model"
    assert seen["base_url"] == "https://image.example/v1"

    seen.clear()

    def fake_launch_media(**kwargs):
        seen.update(kwargs)
        raise PromoError("stop after capture")

    monkeypatch.setattr("opc_agent.assistant.generate_launch_media_assets", fake_launch_media)
    with pytest.raises(ToolException):
        tools["generate_launch_media"].invoke(
            {
                "image_path": "data/sample_product.png",
                "product_name": "测试产品",
                "product_info": "测试产品信息",
                "mode": "offline",
            }
        )
    assert seen["api_key"] == "image-key"
    assert seen["model"] == "image-model"
    assert seen["base_url"] == "https://image.example/v1"


def test_search_tools_use_search_channel_credentials(tmp_path, monkeypatch):
    project = _project(tmp_path)
    config = _channel_config(project)
    tools = {tool.name: tool for tool in build_tools(config)}
    seen = {}

    def fake_search(**kwargs):
        seen.update(kwargs)
        raise SocialSearchError("stop after capture")

    monkeypatch.setattr("opc_agent.assistant.run_social_search", fake_search)
    with pytest.raises(ToolException):
        tools["social_search"].invoke({"keywords": ["通勤咖啡"]})
    assert seen["api_key"] == "search-key"
    assert seen["model"] == "search-model"
    assert seen["base_url"] == "https://search.example/v1"

    seen.clear()

    def fake_users(**kwargs):
        seen.update(kwargs)
        raise SocialUsersError("stop after capture")

    monkeypatch.setattr("opc_agent.assistant.run_social_users", fake_users)
    with pytest.raises(ToolException):
        tools["search_social_users"].invoke({"keywords": ["通勤咖啡"]})
    assert seen["api_key"] == "search-key"
    assert seen["model"] == "search-model"
    assert seen["base_url"] == "https://search.example/v1"
