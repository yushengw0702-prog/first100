"""Render an editable project.json with local images, without a network connection."""

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

FPS = 30
SECONDS = 15


def score(path, mix, cuts=None):
    """Five 3-second phrases. Generate percussion, bass and stereo plucks locally."""
    rate = 44100
    samples = np.zeros((rate * SECONDS, 2))
    rng = np.random.default_rng(802 + mix)
    beat = [0.5, 0.375, 0.6][mix]
    roots = [[53, 50, 46, 48, 53], [45, 41, 43, 40, 45], [50, 55, 52, 55, 50]][mix]
    motif = [[0, 7, 12, 16, 14, 7], [0, 12, 7, 15, 12, 7, 10, 7], [12, 16, 19, 26, 19]]

    def add(start, tone, pan=0):
        start = int(start * rate)
        segment = samples[start : start + len(tone)]
        segment += tone[: len(segment), None] * np.array([1 - pan, 1 + pan])

    for scene, root in enumerate(roots):
        for n in range(round(6 / beat)):
            start = scene * 3 + n * beat / 2
            if start >= 14.55:
                break
            t = np.arange(rate) / rate
            freq = 440 * 2 ** ((root - 69) / 12)
            if n % 4 == 0 or (mix == 1 and n % 8 == 6):
                kick = np.sin(2 * np.pi * (49 * t + 2.6 * (1 - np.exp(-46 * t))))
                add(start, 0.42 * kick * np.exp(-16 * t))
                add(
                    start,
                    0.24
                    * np.sin(np.pi * freq * t)
                    * np.exp(-5 * t)
                    * (1 - np.exp(-80 * t)),
                )
            noise = rng.standard_normal(len(t))
            add(
                start,
                0.038
                * np.diff(noise, prepend=0)
                * np.exp(-t * (32 if n % 4 == 2 else 100)),
            )
            if n % 2 == 0 or n % 5 == 3:
                note = motif[mix][(n // 2 + scene) % len(motif[mix])]
                phase = 2 * np.pi * freq * 2 ** ((note + 12) / 12) * t
                sound = (
                    np.sin(phase) + 0.24 * np.sin(2 * phase) + 0.11 * np.sin(3 * phase)
                )
                tone = (
                    0.145
                    * sound
                    * np.exp(-t * [9, 14, 6][mix])
                    * (1 - np.exp(-500 * t))
                )
                pan = 0.35 * np.sin(n + scene)
                add(start, tone, pan)
                add(start + beat * 0.75, tone * 0.26, -pan)
        if scene:
            t = np.linspace(0, 1, rate // 4)
            add(scene * 3 - 0.25, 0.032 * rng.standard_normal(len(t)) * t**3)
    for cut in cuts or []:
        edge = cut["start"] / FPS
        if edge < 0.2:
            continue
        t = np.linspace(0, 1, int(0.16 * rate))
        add(
            edge - 0.16,
            0.06 * rng.standard_normal(len(t)) * t**2,
            0.5 * (-1) ** cut["cue"],
        )
        add(edge, 0.18 * np.sin(2 * np.pi * (95 * t - 25 * t * t)) * np.exp(-t * 12))
    samples[-rate // 2 :] *= np.linspace(1, 0, rate // 2)[:, None]
    with wave.open(str(path), "wb") as f:
        f.setparams((2, 2, rate, 0, "NONE", ""))
        f.writeframes((np.tanh(samples * 1.5) * 28500).astype("<i2").tobytes())


def stamp(frame):
    ms = round(frame * 1000 / FPS)
    return f"00:00:{ms // 1000:02},{ms % 1000:03}"


def subtitles(lines, marks=None):
    marks = marks or list(range(0, 451, 90))
    return "\n".join(
        f"{i + 1}\n{stamp(marks[i])} --> {stamp(marks[i + 1])}\n{line}\n"
        for i, line in enumerate(lines)
    )


def footage(folder, project, dest):
    source = (folder / "capture.mp4").resolve()
    if source.parent != folder or not source.is_file():
        raise ValueError("Missing capture.mp4")
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(source),
            "-q:v",
            "2",
            "-start_number",
            "0",
            "-frames:v",
            "3600",
            str(dest / "%05d.jpg"),
        ],
        check=True,
        timeout=90,
    )
    for film in project["films"]:
        if film["cuts"][0]["start"] != 0 or film["cuts"][-1]["end"] != 450:
            raise ValueError("Invalid duration")


def render_frame(page, index, frame, film, project, dest):
    if film.get("mode") == "motion" or not project.get("clips"):
        return page.evaluate("([i,t])=>drawFrame(i,t)", [index, frame / FPS])
    cut = next(c for c in film["cuts"] if c["start"] <= frame < c["end"])
    clip = project["clips"][cut["clip"]]
    u = (frame - cut["start"]) / max(1, cut["end"] - cut["start"] - 1)
    # Accelerate in the middle of an action. Leave a beat to read the response.
    speed = u * u * (3 - 2 * u) * 0.32 + u * 0.68
    speed = cut.get("in", 0) + speed * (cut.get("out", 1) - cut.get("in", 0))
    pos = clip["first"] + round(speed * (clip["frames"] - 1))
    src = base64.b64encode((dest / f"{pos:05d}.jpg").read_bytes()).decode()
    return page.evaluate("args=>liveFrame(...args)", [index, frame, cut, src])


def encode(page, folder, index, film, project, dest):
    name = f"promo-{index + 1}"
    wav = folder / f"{name}.wav"
    mp4 = folder / f"{name}.mp4"
    motion = film.get("mode") == "motion"
    score(wav, index, None if motion else film.get("cuts"))
    (folder / f"{name}.srt").write_text(
        subtitles(film["lines"], None if motion else film.get("marks")), encoding="utf8"
    )
    cmd = [
        "ffmpeg",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "image2pipe",
        "-framerate",
        str(FPS),
        "-vcodec",
        "mjpeg",
        "-i",
        "-",
        "-i",
        str(wav),
        "-c:v",
        "libx264",
        "-crf",
        "17",
        "-threads",
        "4",
        "-preset",
        "veryfast",
        "-vf",
        "scale=in_range=full:out_range=tv,format=yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-movflags",
        "+faststart",
        str(mp4),
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        try:
            for frame in range(SECONDS * FPS):
                data = base64.b64decode(
                    render_frame(page, index, frame, film, project, dest)
                )
                proc.stdin.write(data)
                if frame == FPS:
                    (folder / f"{name}.jpg").write_bytes(data)
            proc.stdin.close()
            if proc.wait(timeout=40):
                raise RuntimeError(f"Failed to encode {name}")
        finally:
            if proc.poll() is None:
                proc.kill()
    wav.unlink()
    info = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(mp4)]
        )
    )
    video, audio = info["streams"]
    if (
        int(video["nb_frames"]) != FPS * SECONDS
        or float(video["duration"]) != SECONDS
        or video["width"] != 1080
        or video["height"] != 1440
        or audio["codec_name"] != "aac"
    ):
        raise ValueError(f"Invalid media: {name}")


def main(folder):
    project = json.loads((folder / "project.json").read_text(encoding="utf8"))
    films = project["films"]
    if len(films) != 3 or any(len(f["lines"]) != 5 for f in films):
        raise ValueError("Expected three films with five captions each")
    images = []
    for filename in project["images"]:
        path = (folder / filename).resolve()
        if path.parent != folder or path.suffix.lower() not in (".jpg", ".png"):
            raise ValueError("Use local JPG or PNG files in the project directory")
        mime = "jpeg" if path.suffix.lower() == ".jpg" else "png"
        images.append(
            f"data:image/{mime};base64," + base64.b64encode(path.read_bytes()).decode()
        )
    project["images"] = images
    chrome = os.getenv("PLAYWRIGHT_BROWSER_EXECUTABLE") or next(
        (
            shutil.which(x)
            for x in (
                "google-chrome",
                "chromium",
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            )
            if shutil.which(x)
        ),
        None,
    )
    with tempfile.TemporaryDirectory(dir=folder) as tmp, sync_playwright() as pw:
        dest = Path(tmp)
        if project.get("clips"):
            footage(folder, project, dest)
        browser = pw.chromium.launch(executable_path=chrome, headless=True)
        page = browser.new_page(offline=True)
        page.add_script_tag(path=Path(__file__).with_name("motion.js"))
        page.evaluate("p => setup(p)", project)
        for i, film in enumerate(films):
            print(i + 1, flush=True)
            encode(page, folder, i, film, project, dest)
        browser.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
