import json
import shutil
import wave
import zipfile
from pathlib import Path

import pytest
from langchain_core.tools import ToolException

from opc_agent import launch_media
from opc_agent.assistant import AssistantConfig, MEDIA_URL_RE, build_tools

ROOT = Path(__file__).resolve().parents[1]


def _project(tmp_path: Path) -> Path:
    project = tmp_path / "project"
    (project / "runs").mkdir(parents=True)
    (project / "data").mkdir(parents=True)
    (project / "config").mkdir(parents=True)
    shutil.copy(ROOT / "data" / "sample_product.png", project / "data" / "sample_product.png")
    shutil.copy(
        ROOT / "data" / "social_search_demo.csv",
        project / "data" / "social_search_demo.csv",
    )
    shutil.copy(ROOT / "config" / "brand.example.json", project / "config" / "brand.example.json")
    return project


def _tools(project: Path) -> dict:
    config = AssistantConfig(project_root=project, api_key="test-key", model="test-model")
    return {tool.name: tool for tool in build_tools(config)}


def test_write_project_file_stays_under_runs_and_reads_back(tmp_path):
    project = _project(tmp_path)
    tools = _tools(project)
    out = json.loads(
        tools["write_project_file"].invoke(
            {
                "path": "runs/launch/mellow/内部/产品确认单-v01.md",
                "content": "# 产品确认单\n\n状态：草稿\n",
            }
        )
    )
    assert out["readback_ok"] is True
    assert out["created"] is True
    target = project / "runs" / "launch" / "mellow" / "内部" / "产品确认单-v01.md"
    assert target.exists()
    with pytest.raises(ToolException):
        tools["write_project_file"].invoke(
            {"path": "runs/launch/mellow/内部/产品确认单-v01.md", "content": "x"}
        )
    with pytest.raises(ToolException):
        tools["write_project_file"].invoke({"path": "runs/media/evil.html", "content": "x"})
    with pytest.raises(ToolException):
        tools["write_project_file"].invoke({"path": "runs/published/evil.html", "content": "x"})
    with pytest.raises(ToolException):
        tools["write_project_file"].invoke({"path": ".env", "content": "x"})


def test_search_social_users_import_aggregates_authors(tmp_path):
    project = _project(tmp_path)
    tools = _tools(project)
    out = json.loads(
        tools["search_social_users"].invoke(
            {
                "keywords": ["通勤咖啡", "办公室咖啡"],
                "platforms": ["douyin", "xiaohongshu"],
                "limit_per_keyword": 10,
                "max_users": 10,
                "source_path": "data/social_search_demo.csv",
                "provider": "import",
                "enrich_profiles": False,
            }
        )
    )
    assert out["summary"]["post_count"] == 10
    assert out["summary"]["user_count"] == 10
    assert out["summary"]["platform_user_counts"]["douyin"] == 5
    assert out["summary"]["platform_user_counts"]["xiaohongshu"] == 5
    assert (project / out["users_json"]).exists()
    assert (project / out["users_csv"]).exists()
    assert out["users_preview"][0]["nickname"]
    assert out["users_preview"][0]["sample_posts"]
    assert "公开" in out["summary"]["note"]


def test_generate_launch_media_offline_generates_poster_video_metadata(tmp_path, monkeypatch):
    project = _project(tmp_path)
    tools = _tools(project)
    calls = []

    def fake_render(**kwargs):
        calls.append(kwargs)
        kwargs["output_path"].write_bytes(b"fake-mp4-bytes")
        kwargs["log_path"].write_text("fake render\n", encoding="utf-8")
        return {"renderer": "fake-remotion", "elapsed_seconds": 0.01}

    monkeypatch.setattr(launch_media, "_render_video", fake_render)
    audio_file = project / "data" / "tone.wav"
    with wave.open(str(audio_file), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(22050)
        handle.writeframes(b"\x00\x00" * 2205)
    out = json.loads(
        tools["generate_launch_media"].invoke(
            {
                "image_path": "data/sample_product.png",
                "audio_path": "data/tone.wav",
                "product_name": "测试修护面霜",
                "product_info": "轻盈不黏腻的日常修护面霜，主打屏障修护与长效保湿",
                "brand_name": "测试品牌",
                "style": "editorial",
                "mode": "offline",
            }
        )
    )
    assert calls, "Remotion render entry should have been called"
    assert out["media_urls"][0].startswith("/media/launch/")
    assert any(url.endswith(".mp4") for url in out["media_urls"])
    for key in ("poster_3x4", "poster_square", "cover", "video", "subtitles", "script", "manifest"):
        assert (project / out[key]).exists(), key
    assert (project / out["remotion_project"] / "props.json").exists()
    props = json.loads((project / out["remotion_project"] / "props.json").read_text(encoding="utf-8"))
    assert props["audio"].startswith("data:audio/")
    assert (project / out["audio_source"]).exists()
    assert "note" in out and "尚未发布" in out["note"]


def test_publish_launch_kit_requires_authorization_and_excludes_internal_files(tmp_path):
    project = _project(tmp_path)
    tools = _tools(project)
    launch_dir = project / "runs" / "media" / "launch" / "launch-test"
    launch_dir.mkdir(parents=True)
    (launch_dir / "promo-30s-1080x1440.mp4").write_bytes(b"fake-video")
    (launch_dir / "poster-1080x1440.png").write_bytes(b"fake-poster")
    (launch_dir / "cover.png").write_bytes(b"fake-cover")
    (launch_dir / "subtitles.srt").write_text("1\n00:00:00,000 --> 00:00:03,000\nhello\n", encoding="utf-8")
    (launch_dir / "launch_media.json").write_text('{"internal": "do-not-publish"}', encoding="utf-8")

    with pytest.raises(ToolException):
        tools["publish_launch_kit"].invoke(
            {
                "launch_dir": "runs/media/launch/launch-test",
                "slug": "mellow-test",
                "title": "测试发布",
                "public_copy": "公开文案",
                "authorization_quote": "",
            }
        )
    out = json.loads(
        tools["publish_launch_kit"].invoke(
            {
                "launch_dir": "runs/media/launch/launch-test",
                "slug": "mellow-test",
                "title": "测试发布",
                "public_copy": "公开文案\n\n第二段",
                "authorization_quote": "我确认授权发布这些公开素材。",
            }
        )
    )
    page = project / out["page_path"]
    assert page.exists()
    html = page.read_text(encoding="utf-8")
    assert "测试发布" in html and "公开文案" in html
    assert "promo-30s-1080x1440.mp4" in html
    public_dir = project / out["public_dir"]
    assert not (public_dir / "launch_media.json").exists()
    assert "do-not-publish" not in html
    assert "我确认授权发布" not in html
    assert "我确认授权发布" not in (project / out["manifest_path"]).read_text(encoding="utf-8")
    assert "我确认授权发布" in (project / out["record_path"]).read_text(encoding="utf-8")
    with zipfile.ZipFile(project / out["zip_path"]) as zf:
        names = zf.namelist()
    assert "index.html" in names and "promo-30s-1080x1440.mp4" in names
    assert "launch_media.json" not in names


def test_media_url_regex_covers_launch_and_probe_media():
    text = (
        "/media/launch/launch-1/poster-1080x1440.png "
        "/media/launch/launch-1/promo-30s-1080x1440.mp4 "
        "/media/probes/demo-1/demo.webm "
        "/media/promo/x.png /media/uploads/y.jpg"
    )
    found = MEDIA_URL_RE.findall(text)
    assert len(found) == 5
    assert "/media/launch/launch-1/promo-30s-1080x1440.mp4" in found
    assert "/media/probes/demo-1/demo.webm" in found


def test_outreach_drafts_can_use_search_users_without_screening_run(tmp_path):
    project = _project(tmp_path)
    tools = _tools(project)
    users_dir = project / "runs" / "search" / "users-demo"
    users_dir.mkdir(parents=True)
    (users_dir / "users.json").write_text(
        json.dumps(
            [
                {
                    "platform": "douyin",
                    "platform_label": "抖音",
                    "nickname": "咖啡阿文",
                    "user_id": "u1",
                    "profile_url": "https://www.douyin.com/user/demo",
                    "bio": "分享通勤咖啡与手冲咖啡",
                    "matched_keywords": ["通勤咖啡"],
                    "sample_posts": [
                        {
                            "title": "三分钟通勤咖啡",
                            "summary": "用便携浓缩液做通勤咖啡，重点讲省时",
                            "url": "https://www.douyin.com/video/123",
                        }
                    ],
                    "matched_reason": "公开主页与作品均与通勤咖啡相关",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    out = json.loads(
        tools["generate_outreach_drafts"].invoke(
            {
                "users_path": "runs/search/users-demo",
                "brand_path": "config/brand.example.json",
                "mode": "offline",
            }
        )
    )
    assert out["source"] == "search_users"
    assert out["draft_count"] == 1
    assert out["review_required"] is True
    for key in ("output_dir", "outputs", "note"):
        assert out.get(key)
    drafts_jsonl = project / out["outputs"][1]
    rows = [json.loads(line) for line in drafts_jsonl.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert rows[0]["send_status"] == "未发送"
    assert rows[0]["approval_status"] == "待人工确认"
    assert "搜索用户" in rows[0]["review_status"]
    assert (project / out["outputs"][2]).exists()
    with pytest.raises(ToolException):
        tools["generate_outreach_drafts"].invoke(
            {
                "run_dir": "runs/demo",
                "users_path": "runs/search/users-demo",
                "mode": "offline",
            }
        )
