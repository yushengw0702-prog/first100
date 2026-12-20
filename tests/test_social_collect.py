from pathlib import Path

import pytest
from langchain_core.tools import ToolException

from opc_agent import social_collect
from opc_agent.assistant import AssistantConfig, build_tools
from opc_agent.social_collect import (
    SocialCollectError,
    check_collector_available,
    normalize_platforms,
)

ROOT = Path(__file__).resolve().parents[1]


def test_normalize_platforms_aliases_and_default():
    assert normalize_platforms(None) == ["xiaohongshu", "douyin"]
    assert normalize_platforms(["xhs", "dy", "小红书"]) == ["xiaohongshu", "douyin"]
    with pytest.raises(SocialCollectError):
        normalize_platforms(["weibo"])


def test_check_collector_available_reports_login_required_when_cdp_down(monkeypatch):
    monkeypatch.setattr(social_collect, "_http_json", lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
    status = check_collector_available()
    assert status["available"] is False
    assert "需要登录态/采集服务未启动" in status["message"]


def test_search_platform_users_is_registered_with_new_tool(monkeypatch):
    tools = build_tools(AssistantConfig(project_root=ROOT))
    names = [tool.name for tool in tools]
    assert "search_platform_users" in names
    assert "generate_promo_trio" in names
    assert len(set(names)) == len(names) == 18


def test_search_platform_users_does_not_fallback_when_cdp_unavailable(monkeypatch):
    monkeypatch.setattr(
        "opc_agent.assistant.check_collector_available",
        lambda: {"available": False, "message": "需要登录态/采集服务未启动：CDP 不可用"},
    )
    tools = build_tools(AssistantConfig(project_root=ROOT))
    tool = next(t for t in tools if t.name == "search_platform_users")
    with pytest.raises(ToolException) as excinfo:
        tool.invoke({"keyword": "解压玩具"})
    assert "需要登录态/采集服务未启动" in str(excinfo.value)


def test_progress_sink_emits_stage_events_through_stream_wrapper():
    from opc_agent.assistant import _emit_progress
    from opc_agent.webapp import _iter_with_heartbeat

    def source():
        _emit_progress("tool_progress", "正在搜索：小红书「测试」…")
        yield {"type": "stage", "stage": "tool", "label": "after"}

    items = list(_iter_with_heartbeat(source(), interval=0.05))
    labels = [item.get("label") for item in items]
    assert "正在搜索：小红书「测试」…" in labels
