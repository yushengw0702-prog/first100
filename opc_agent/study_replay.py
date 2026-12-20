"""Local recording analysis. Never send frames, OCR text or keystrokes to the model."""

import json
import logging
import subprocess
import sys
from pathlib import Path

FPS = 6
VERSION = 1
GRID = (32, 20)


def inspect_recording(path, controls, windows=None):
    """Isolate native video processing, including corrupt uploads, from the web server."""
    try:
        task = subprocess.run(
            [sys.executable, "-m", "opc_agent.study_replay", str(path)],
            input=json.dumps([controls, windows or []]),
            text=True,
            capture_output=True,
            timeout=150,
            check=True,
            cwd=Path(__file__).resolve().parents[1],
        )
        return json.loads(task.stdout)
    except (subprocess.SubprocessError, OSError, ValueError):
        logging.getLogger(__name__).warning(
            "Could not analyze recording, original retained for playback"
        )
        return {
            "error": "录屏分析未完成，仍可查看原视频。请检查文件和本机 FFmpeg 后重新分析。"
        }


def frames(path):
    # Force a local video container. Do not let uploads refer to external resources.
    fmt = "matroska" if path.suffix == ".webm" else "mov"
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-protocol_whitelist",
        "file",
        "-threads",
        "2",
        "-f",
        fmt,
        "-i",
        str(path),
        "-an",
        "-sn",
        "-dn",
        "-t",
        "600",
        "-vf",
        f"fps={FPS},scale=640:640:force_original_aspect_ratio=decrease",
        "-f",
        "image2pipe",
        "-vcodec",
        "ppm",
        "-",
    ]
    with subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as proc:
        try:
            while proc.stdout.readline() == b"P6\n":
                w, h = map(int, proc.stdout.readline().split())
                if max(w, h) > 640 or proc.stdout.readline() != b"255\n":
                    raise ValueError("Unexpected frame")
                payload = proc.stdout.read(w * h * 3)
                if len(payload) != w * h * 3:
                    raise ValueError("Truncated frame")
                yield np.frombuffer(payload, np.uint8).reshape(h, w, 3)
            if proc.wait():
                raise ValueError("Decode failed")
        finally:
            if proc.poll() is None:
                proc.kill()


def region(x, y):
    return (
        ("左上", "上方", "右上"),
        ("左侧", "中央", "右侧"),
        ("左下", "下方", "右下"),
    )[min(2, int(y * 3))][min(2, int(x * 3))] + "区域"


def name_control(x, y, controls):
    ranked = sorted(
        ((cx - x) ** 2 + ((cy - y) * 1.4) ** 2, label)
        for label, (cx, cy) in controls.items()
    )
    if (
        ranked
        and ranked[0][0] < 0.044**2
        and (len(ranked) == 1 or ranked[0][0] < 0.64 * ranked[1][0])
    ):
        return ranked[0][1], True
    return region(x, y), False


def local_change(mask, before, after):
    """Reject broad reflows. Favor small, dense state changes over moving edges."""
    h, w = mask.shape
    binary = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    boxes, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = None
    for shape in boxes:
        x, y, bw, bh = cv2.boundingRect(shape)
        if not (6 <= bw <= w * 0.32 and 5 <= bh <= h * 0.19 and 0.38 < bw / bh < 11):
            continue
        sub = mask[y : y + bh, x : x + bw]
        area = cv2.countNonZero(sub)
        if area < max(32, w * h * 0.00018) or area / (bw * bh) < 0.13:
            continue
        # Score changed patches by area and contrast.
        delta = cv2.absdiff(
            before[y : y + bh, x : x + bw], after[y : y + bh, x : x + bw]
        )
        score = area**0.5 * min(1, cv2.mean(delta)[0] / 36)
        if not best or score > best[0]:
            best = (score, (x + bw / 2) / w, (y + bh / 2) / h, area / (bw * bh))
    return best


def analyze(path, controls, windows):
    heat = np.zeros(GRID[::-1], np.float32)
    activity, points, scrolls = [], [], []
    previous = None
    elapsed = 0
    sampled = 0
    quiet = longest = 0
    last_box = None
    for index, frame in enumerate(frames(path)):
        t = index / FPS
        elapsed = (index + 1) / FPS
        if index % 3 == 0:
            activity.append(0)
        box = next((s for s in reversed(windows) if s["t"] <= t), None)
        if windows and (not box or not box["visible"]):
            previous = None
            continue
        h, w = frame.shape[:2]
        left, top, right, bottom = box["bounds"] if box else (0, 0, 1, 1)
        crop = frame[
            round(top * h) : round(bottom * h), round(left * w) : round(right * w)
        ]
        if min(crop.shape[:2]) < 40:
            previous = None
            continue
        sampled += 1
        gray = cv2.GaussianBlur(cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY), (3, 3), 0)
        if previous is None or previous.shape != gray.shape or box != last_box:
            previous = gray
            last_box = box
            quiet = 0
            continue
        # Luminance threshold suppresses compression noise.
        diff = cv2.absdiff(previous, gray)
        mask = cv2.threshold(diff, 21, 255, cv2.THRESH_BINARY)[1]
        rate = cv2.countNonZero(mask) / mask.size
        activity[-1] = max(activity[-1], round(rate * 100, 2))
        quiet = quiet + 1 if rate < 0.0008 else 0
        longest = max(longest, quiet)
        scrolling = False
        if rate > 0.04:
            # Translation shared by the entire viewport is likely scrolling or a pan.
            a, b = (
                cv2.resize(im, (192, 144)).astype(np.float32) for im in (previous, gray)
            )
            (dx, dy), quality = cv2.phaseCorrelate(a, b)
            if quality > 0.42 and abs(dx) < 2 and 3 < abs(dy) < 65:
                scrolling = True
                direction = "画面上移" if dy < 0 else "画面下移"
                if (
                    scrolls
                    and scrolls[-1]["label"] == direction
                    and t - scrolls[-1]["end"] < 0.65
                ):
                    scrolls[-1]["end"] = round(t, 2)
                elif len(scrolls) < 60:
                    scrolls.append(
                        {"t": round(t, 2), "end": round(t, 2), "label": direction}
                    )
        if not scrolling and 0.0001 < rate < 0.23:
            layer = np.zeros((h, w), np.uint8)
            layer[
                round(top * h) : round(bottom * h), round(left * w) : round(right * w)
            ] = mask
            heat += cv2.resize(layer, GRID, interpolation=cv2.INTER_AREA) / 255
            result = local_change(mask, previous, gray)
            if result:
                score, x, y, density = result
                label, named = name_control(x, y, controls)
                px, py = left + x * (right - left), top + y * (bottom - top)
                # Collapse hover, press and release within the same short burst.
                nearby = next(
                    (
                        p
                        for p in reversed(points[-8:])
                        if t - p["end"] < 0.67
                        and abs(p["x"] - px) < 0.045
                        and abs(p["y"] - py) < 0.055
                    ),
                    None,
                )
                if nearby:
                    nearby["end"] = t
                    nearby["frames"] += 1
                elif len(points) < 500:
                    points.append(
                        {
                            "t": round(t, 2),
                            "end": t,
                            "frames": 1,
                            "x": round(px, 4),
                            "y": round(py, 4),
                            "label": label,
                            "named": named,
                            "dense": density > 0.6,
                            "score": round(score, 2),
                        }
                    )
        previous = gray
    if not sampled:
        raise ValueError("No valid frames")
    valid = []
    for p in points:
        span = p.pop("end") - p["t"]
        score = p.pop("score")
        dense = p.pop("dense")
        if span > 1.55 or (
            not p["named"]
            and (p["frames"] < 2 or score < 9)
            and not (dense and score > 16)
        ):
            continue
        p["kind"] = "控件附近变化" if p["named"] else "局部变化"
        valid.append(p)
    return {
        "version": VERSION,
        "duration": round(elapsed, 2),
        "coverage": round(sampled / FPS, 2),
        "activity": activity,
        "scrolls": scrolls,
        "quiet": round(longest / FPS, 2),
        "grid": list(GRID),
        "heat": np.rint(heat * 100).astype(int).flatten().tolist(),
        "points": valid[:120],
        "truncated": len(valid) > 120 or len(points) >= 500,
        "cropped": bool(windows),
    }


if __name__ == "__main__":
    import cv2
    import numpy as np

    cv2.setNumThreads(1)
    print(json.dumps(analyze(Path(sys.argv[1]), *json.load(sys.stdin))))


STEP_LABELS = {
    "start": "开始试玩",
    "change": "修改设计",
    "save": "保存作品",
    "inspect": "查看定制说明",
    "export": "导出说明",
    "order": "提交订单",
}


def build(path, controls, row):
    result = inspect_recording(path, controls, row.get("video_windows"))
    if result.get("error"):
        return result
    if path.suffix == ".webm":
        # MediaRecorder WebM often omits duration and seek cues. Index a playback copy.
        indexed = path.with_suffix(".indexed.webm")
        try:
            subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-y",
                    "-protocol_whitelist",
                    "file",
                    "-f",
                    "matroska",
                    "-i",
                    str(path),
                    "-map",
                    "0:v:0",
                    "-c",
                    "copy",
                    str(indexed),
                ],
                check=True,
                timeout=25,
                stderr=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError):
            indexed.unlink(missing_ok=True)
    events = result["points"]
    for button in row.get("video_buttons", []):
        if button["t"] > result["duration"]:
            continue
        events[:] = [
            p
            for p in events
            if not (
                abs(p["t"] - button["t"]) < 0.8
                and abs(p["x"] - button["x"]) < 0.06
                and abs(p["y"] - button["y"]) < 0.06
            )
        ]
        # Preserve each distinct site event, including consecutive taps.
    for button in row.get("video_buttons", []):
        if button["t"] <= result["duration"]:
            events.append(
                {**button, "source": "site", "label": STEP_LABELS[button["step"]]}
            )
    events.sort(key=lambda p: p["t"])
    return result


def demo(path):
    raw = inspect_recording(path, {})
    if raw.get("error"):
        return raw
    clips = json.loads(path.with_name("project.json").read_text())["clips"]
    marks = []
    for clip in clips:
        if clip.get("kind") not in ("click", "choose") or not clip.get("point"):
            continue
        x, y = clip["point"]
        start = clip["first"] / 30
        end = start + clip["frames"] / 30
        hits = [
            p
            for p in raw["points"]
            if start <= p["t"] < end
            and abs(p["x"] - x) < 0.04
            and abs(p["y"] - y) < 0.04
        ]
        marks.append(
            {
                "t": round(hits[0]["t"] if hits else (start + end) / 2, 2),
                "x": x,
                "y": y,
                "label": clip["label"].removeprefix("点击 "),
                "source": "demo",
                "matched": bool(hits),
            }
        )
    raw["points"] = marks
    return raw


def evidence(pid, replay):
    if not replay or replay.get("error"):
        return None
    points = [
        (i, p) for i, p in enumerate(replay["points"], 1) if p.get("review") != "reject"
    ]
    points.sort(
        key=lambda item: (
            not (item[1].get("source") == "site" or item[1].get("review") == "confirm"),
            not item[1].get("named"),
        )
    )
    return {
        "分析秒数": replay["coverage"],
        "最长低变化秒数": replay["quiet"],
        "位置线索总数": len(points),
        "疑似滚动片段数": len(replay.get("scrolls", [])),
        "片段": [
            {
                "ref": f"{pid}:v{i}",
                "秒": p["t"],
                "位置": p["label"],
                "来源": "网站按钮上报"
                if p.get("source") == "site"
                else "人工回看确认"
                if p.get("review") == "confirm"
                else "画面变化推测，未经确认",
            }
            for i, p in sorted(points[:18])
        ],
    }
