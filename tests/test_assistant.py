import json
import os
import shutil
from pathlib import Path

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import ToolException
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import Field

from opc_agent.assistant import AssistantConfig, _system_prompt, build_tools, iter_agent_turn, run_agent_turn
from opc_agent.config import load_env_file
from opc_agent.outreach import apply_review_decisions

ROOT = Path(__file__).resolve().parents[1]


class ScriptedChatModel(BaseChatModel):
    responses: list[AIMessage]
    seen: list[list[str]] = Field(default_factory=list)
    cursor: int = 0

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append([str(message.content) for message in messages])
        if self.cursor >= len(self.responses):
            raise RuntimeError("scripted responses exhausted")
        response = self.responses[self.cursor]
        self.cursor += 1
        return ChatResult(generations=[ChatGeneration(message=response)])

    def bind_tools(self, tools, **kwargs):
        return self


def test_system_prompt_loads_persistent_launch_kit_hard_rules():
    prompt = _system_prompt()
    assert "硬性规则（持久记忆" in prompt
    assert "url-to-launch-kit" in prompt
    assert "内部/产品确认单-v01.md" in prompt
    assert "先写脚本" in prompt
    assert "Remotion" in prompt
    assert "generate_launch_media" in prompt
    assert "search_social_users" in prompt
    assert "inspect_product_url" in prompt
    assert "record_product_demo" in prompt
    assert "write_project_file" in prompt
    assert "publish_launch_kit" in prompt
    assert (ROOT / "memory" / "url-to-launch-kit" / "SKILL.md").exists()
    assert (ROOT / "memory" / "url-to-launch-kit" / "assets" / "product-intake.md").exists()


def _make_project(tmp_path: Path) -> Path:
    project = tmp_path / "project"
    (project / "config").mkdir(parents=True)
    (project / "data").mkdir(parents=True)
    (project / "runs").mkdir(parents=True)
    for name in ("rules.json", "weights.json", "brand.example.json"):
        shutil.copy(ROOT / "config" / name, project / "config" / name)
    shutil.copy(ROOT / "data" / "sample_comments.csv", project / "data" / "sample_comments.csv")
    shutil.copy(ROOT / "data" / "sample_product.png", project / "data" / "sample_product.png")
    shutil.copy(ROOT / "data" / "social_search_demo.csv", project / "data" / "social_search_demo.csv")
    return project


def test_agent_loop_executes_tools_and_remembers_thread(tmp_path):
    project = tmp_path / "project"
    (project / "data").mkdir(parents=True)
    (project / "data" / "example.csv").write_text("a\n1\n", encoding="utf-8")
    (project / ".env").write_text("SECRET=1\n", encoding="utf-8")
    config = AssistantConfig(
        api_key="test-key",
        model="test-model",
        project_root=project,
        checkpoint_db=tmp_path / "checkpoints.sqlite",
    )
    call = {
        "name": "list_project_files",
        "args": {"directory": "data", "pattern": "*.csv", "max_results": 10},
        "id": "call-1",
        "type": "tool_call",
    }
    model = ScriptedChatModel(
        responses=[
            AIMessage(content="", tool_calls=[call]),
            AIMessage(content="找到 example.csv。"),
        ]
    )
    saver = InMemorySaver()
    first = run_agent_turn(config, "列出 data 下的 CSV 文件", "thread-1", model=model, checkpointer=saver)
    assert first["reply"] == "找到 example.csv。"
    assert [event["kind"] for event in first["events"]] == ["assistant", "tool", "assistant"]
    assert "data/example.csv" in first["events"][1]["content"]
    assert ".env" not in first["events"][1]["content"]

    second_model = ScriptedChatModel(responses=[AIMessage(content="第二轮完成")])
    second = run_agent_turn(config, "第二轮", "thread-1", model=second_model, checkpointer=saver)
    assert second["reply"] == "第二轮完成"
    assert [event["kind"] for event in second["events"]] == ["assistant"]
    seen = "\n".join(second_model.seen[0])
    assert "列出 data 下的 CSV 文件" in seen
    assert "找到 example.csv。" in seen
    assert "第二轮" in seen


def test_tools_block_env_and_database_files(tmp_path):
    project = tmp_path / "project"
    (project / "runs").mkdir(parents=True)
    (project / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (project / "runs" / "state.sqlite").write_text("x", encoding="utf-8")
    config = AssistantConfig(project_root=project)
    tools = {tool.name: tool for tool in build_tools(config)}
    listing = tools["list_project_files"].invoke(
        {"directory": ".", "pattern": "*", "max_results": 100}
    )
    assert ".env" not in listing.splitlines()
    assert "runs/state.sqlite" not in listing.splitlines()
    with pytest.raises(ToolException):
        tools["read_project_file"].invoke({"path": ".env"})
    with pytest.raises(ToolException):
        tools["read_project_file"].invoke({"path": "runs/state.sqlite"})


def test_list_project_files_reports_missing_directory_instead_of_raising(tmp_path):
    project = tmp_path / "project"
    (project / "runs").mkdir(parents=True)
    config = AssistantConfig(project_root=project)
    tools = {tool.name: tool for tool in build_tools(config)}
    out = tools["list_project_files"].invoke({"directory": "runs/launch"})
    assert "目录不存在：runs/launch" in out
    assert "write_project_file" in out


def test_tool_exception_is_returned_to_model_instead_of_failing_turn(tmp_path):
    project = tmp_path / "project"
    (project / "runs").mkdir(parents=True)
    config = AssistantConfig(
        api_key="test-key",
        model="test-model",
        project_root=project,
        checkpoint_db=tmp_path / "checkpoints.sqlite",
    )
    model = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "read_project_file",
                        "args": {"path": "runs/does-not-exist.txt"},
                        "id": "call-missing",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="文件不存在，我先改为列一下目录。"),
        ]
    )
    result = run_agent_turn(
        config,
        "读一下 runs/does-not-exist.txt",
        "thread-tool-error",
        model=model,
        checkpointer=InMemorySaver(),
    )
    assert result["reply"] == "文件不存在，我先改为列一下目录。"
    tool_events = [event for event in result["events"] if event["kind"] == "tool"]
    assert len(tool_events) == 1
    assert "工具调用失败" in tool_events[0]["content"]
    assert "路径不存在" in tool_events[0]["content"]


def test_iter_agent_turn_streams_stage_events_and_final_result(tmp_path):
    project = tmp_path / "project"
    (project / "runs").mkdir(parents=True)
    config = AssistantConfig(
        api_key="test-key",
        model="test-model",
        project_root=project,
        checkpoint_db=tmp_path / "checkpoints.sqlite",
    )
    model = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "list_project_files",
                        "args": {"directory": "runs/missing"},
                        "id": "call-list",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="流式回复完成。"),
        ]
    )
    chunks = list(
        iter_agent_turn(
            config,
            "看看有没有文件",
            "thread-stream",
            model=model,
            checkpointer=InMemorySaver(),
        )
    )
    kinds = [chunk["type"] for chunk in chunks]
    assert "stage" in kinds
    assert "event" in kinds
    assert kinds[-1] == "done"
    assert any(chunk.get("stage") == "thinking" for chunk in chunks if chunk["type"] == "stage")
    assert any(
        chunk["type"] == "event" and chunk["event"]["kind"] == "tool" for chunk in chunks
    )
    result = chunks[-1]["result"]
    assert result["reply"] == "流式回复完成。"
    assert [event["kind"] for event in result["events"]] == ["assistant", "tool", "assistant"]


def test_env_file_with_bom_is_loaded(tmp_path):
    env_path = tmp_path / ".env"
    env_path.write_text("\ufeffOPC_TEST_BOM_KEY=ok\n", encoding="utf-8")
    os.environ.pop("OPC_TEST_BOM_KEY", None)
    try:
        load_env_file(env_path)
        assert os.environ.get("OPC_TEST_BOM_KEY") == "ok"
    finally:
        os.environ.pop("OPC_TEST_BOM_KEY", None)


def test_offline_screening_review_queue_and_draft_tools(tmp_path):
    project = _make_project(tmp_path)
    config = AssistantConfig(project_root=project)
    tools = {tool.name: tool for tool in build_tools(config)}
    screening = json.loads(
        tools["run_comment_screening"].invoke(
            {
                "input_path": "data/sample_comments.csv",
                "out_dir": "runs/tool-demo",
                "today": "2026-12-19",
                "mode": "offline",
                "batch_size": 50,
                "resume": False,
            }
        )
    )
    assert screening["main_users"] == 16
    assert screening["summary"]["total"] == 35
    run_dir = project / "runs" / "tool-demo"
    assert (run_dir / "main_list.csv").exists()

    summary = json.loads(tools["get_run_summary"].invoke({"run_dir": "runs/tool-demo"}))
    assert summary["funnel"]["summary"]["after_dedupe_users"] == 16
    assert summary["top_main"]

    decisions = tmp_path / "decisions.csv"
    decisions.write_text(
        "user_id,复核状态,复核备注\n"
        "u008,通过,测试通过\n"
        "u011,通过,测试通过\n",
        encoding="utf-8",
    )
    applied = apply_review_decisions(run_dir, decisions)
    assert applied["approved"] == 2
    assert applied["added"] == 1

    queue = json.loads(tools["list_review_queue"].invoke({"run_dir": "runs/tool-demo"}))
    assert any(row["approved_by_human"] for row in queue["rows"])
    assert queue["status_counts"]["通过"] == 2

    drafts = json.loads(
        tools["generate_outreach_drafts"].invoke(
            {
                "run_dir": "runs/tool-demo",
                "brand_path": "config/brand.example.json",
                "mode": "offline",
                "batch_size": 10,
                "resume": False,
                "overwrite": False,
            }
        )
    )
    assert drafts["approved_count"] == 2
    assert (run_dir / "outreach_drafts.csv").exists()
    assert (run_dir / "outreach_queue.md").exists()

    personas = json.loads(
        tools["generate_user_personas"].invoke(
            {"run_dir": "runs/tool-demo", "mode": "offline", "max_personas": 3}
        )
    )
    assert personas["persona_count"] >= 1
    assert (run_dir / "personas").exists()
    assert any("探索" in caveat for caveat in personas["caveats"])

    promo = json.loads(
        tools["generate_promo_image"].invoke(
            {
                "image_path": "data/sample_product.png",
                "product_name": "测试修护面霜",
                "product_info": "轻盈不黏腻的日常修护面霜，主打屏障修护与长效保湿",
                "brand_name": "测试品牌",
                "style": "editorial",
                "tone": "克制",
                "mode": "offline",
            }
        )
    )
    assert len(promo["images"]) == 2
    assert all(item["media_url"].startswith("/media/promo/") for item in promo["images"])
    assert all((project / item["path"]).exists() for item in promo["images"])

    search = json.loads(
        tools["social_search"].invoke(
            {
                "keywords": ["通勤咖啡", "办公室咖啡"],
                "platforms": ["douyin", "xiaohongshu"],
                "limit_per_keyword": 10,
                "source_path": "data/social_search_demo.csv",
                "provider": "import",
            }
        )
    )
    assert search["summary"]["result_count"] == 10
    assert search["summary"]["platform_counts"]["douyin"] > 0
    assert search["summary"]["platform_counts"]["xiaohongshu"] > 0
