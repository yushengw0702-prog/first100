"""Small local fixtures, without a browser, credentials or participant data."""

import shutil
import subprocess

import pytest

from opc_agent import study_replay


@pytest.mark.skipif(
    not shutil.which("ffmpeg"), reason="FFmpeg required for video analysis"
)
def test_localized_changes_and_button_source(tmp_path):
    path = tmp_path / "test.webm"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=white:s=800x480:d=5:r=12",
            "-vf",
            "drawbox=x=540:y=220:w=120:h=40:c=black:t=fill:enable='between(t,1,1.4)+between(t,3,3.4)'",
            "-c:v",
            "libvpx",
            str(path),
        ],
        check=True,
    )
    row = {
        "video_windows": [{"t": 0, "visible": True, "bounds": [0, 0, 1, 1]}],
        "video_buttons": [{"t": 1, "step": "save", "x": 0.75, "y": 0.5}],
    }
    replay = study_replay.build(path, {"保存": [0.75, 0.5]}, row)
    assert len(replay["points"]) == 2
    assert max(replay["heat"]) > 0
    assert replay["points"][0]["source"] == "site"
    visual = replay["points"][1]
    assert visual["t"] == pytest.approx(3, abs=0.2)
    assert visual["x"] == pytest.approx(0.75, abs=0.02)
    assert visual["y"] == pytest.approx(0.5, abs=0.02)
    assert "source" not in visual
    row["video_windows"][0]["bounds"] = [0, 0, 0.5, 1]
    cropped = study_replay.inspect_recording(path, {}, row["video_windows"])
    assert cropped["points"] == []
    assert not any(cropped["heat"])


def test_review_keeps_reference_numbers_and_omits_rejections():
    record = {
        "points": [
            {"t": 1, "label": "排除项", "review": "reject"},
            {"t": 2, "label": "保存", "review": "confirm"},
            {"t": 3, "label": "中央区域"},
        ],
        "coverage": 4,
        "quiet": 1,
    }
    evidence = study_replay.evidence("P03", record)
    assert [item["ref"] for item in evidence["片段"]] == ["P03:v2", "P03:v3"]
    assert evidence["片段"][0]["来源"] == "人工回看确认"
    assert "未经确认" in evidence["片段"][1]["来源"]
    assert "排除项" not in str(evidence)
