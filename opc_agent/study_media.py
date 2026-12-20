"""Turn First100 product evidence into a versioned url-to-launch-kit project."""

import colorsys
import json
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from zipfile import ZipFile

from PIL import Image, ImageOps

SKILL = Path(__file__).resolve().parents[1] / "memory/url-to-launch-kit"
ANGLES = ("场景篇", "操作篇", "品牌篇")
PRODUCT_FIELDS = ("url", "name", "value", "path")


def product(plan):
    return {key: plan.get(key, "") for key in PRODUCT_FIELDS}


def storyboard(ask, plan, page, source, direction, shots, controls):
    instruction = (SKILL / "references/creative.md").read_text(encoding="utf8")
    request = {
        "product": product(plan),
        "page": page[:5000],
        "source": source[:2400],
        "direction": direction,
        "images": shots,
        "controls": list(controls),
    }
    for attempt in range(2):
        result = ask(instruction, request)
        films = result.get("films")
        if (
            isinstance(films, list)
            and len(films) == 3
            and all(
                isinstance(f, dict)
                and isinstance(f.get("lines"), list)
                and len(f["lines"]) == 5
                and all(
                    isinstance(x, str)
                    and 0 < len(x.strip()) <= 54
                    and not re.search(r"https?://|@|[\r\n]", x)
                    for x in f["lines"]
                )
                for f in films
            )
            and len({f["lines"][0] for f in films}) == 3
        ):
            break
        instruction += "\n上次格式不符。请严格输出三组，每组五句，不含链接、换行或联系方式，开头互不重复。"
    else:
        raise ValueError("Invalid promo storyboard")
    brand = result.get("brand")
    if (
        not isinstance(brand, str)
        or not brand.strip()
        or re.search(r"https?://|@|[\r\n]", brand)
    ):
        brand = plan["name"]
    for film in films:
        film.pop("points", None)
    focus = films[1].get("focus")
    if isinstance(focus, list) and len(focus) == 5:
        films[1]["points"] = [
            controls.get(x) if isinstance(x, str) else None for x in focus
        ]
    return {"brand": brand.strip()[:42], "films": films}


def brand_hue(im):
    colors = im.resize((120, 90)).quantize(24).convert("RGB").getcolors()
    weights = [0.0] * 36
    for count, rgb in colors:
        h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in rgb))
        if s > 0.22 and v > 0.25:
            weights[round(h * 36) % 36] += count * s * s * v
    return 10 * weights.index(max(weights)) if max(weights) else 256


def prepare(folder, board, paths):
    if "recording" in board:
        rec = board["recording"]
        shutil.copyfile(rec["path"], folder / "capture.mp4")
        hue = 256
        if paths:
            with Image.open(paths[0]) as src:
                hue = brand_hue(src.convert("RGB"))
        clips = rec["clips"]
        positions = [0, len(clips) // 4, len(clips) // 2, 3 * len(clips) // 4, len(clips) - 1]
        images = []
        for i, clip_index in enumerate(positions):
            clip = clips[clip_index]
            frame = clip["first"] + max(0, clip["frames"] - 2)
            filename = f"source-{i}.jpg"
            try:
                subprocess.run(
                    ["ffmpeg", "-v", "error", "-y", "-ss", str(frame / 30),
                     "-i", str(folder / "capture.mp4"), "-frames:v", "1", str(folder / filename)],
                    check=True, capture_output=True, timeout=20,
                )
            except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
                continue
            if (folder / filename).is_file():
                images.append(filename)
        if not images and paths:
            with Image.open(paths[0]) as src:
                im = ImageOps.exif_transpose(src).convert("RGB")
                im.thumbnail((2200, 1800))
                im.save(folder / "source-0.jpg", quality=95)
            images = ["source-0.jpg"]
        films = []
        for index, film in enumerate(board["films"]):
            item = dict(film)
            item["mode"] = "live" if index == 1 else "motion"
            item["shots"] = (
                [4, 2, 3, 1, 4] if index == 0 else [3, 1, 4, 2, 4]
            )
            item["shots"] = [n % len(images) for n in item["shots"]] if images else []
            films.append(item)
        project = {
            "brand": board["brand"],
            "hue": hue,
            "films": films,
            "images": images,
            "clips": clips,
            "recording": rec["status"],
        }
        (folder / "project.json").write_text(
            json.dumps(project, ensure_ascii=False, indent=2), encoding="utf8"
        )
        return
    images = []
    hue = 256
    for i, path in enumerate(paths):
        with Image.open(path) as src:
            im = ImageOps.exif_transpose(src).convert("RGB")
            im.thumbnail((2200, 1800))
            if not i:
                hue = brand_hue(im)
            # Preserve tall posters inside the landscape shot area.
            if im.width < im.height:
                im = ImageOps.pad(
                    im, (int(im.height * 1.4), im.height), color=im.getpixel((0, 0))
                )
            filename = f"source-{i}.jpg"
            im.save(folder / filename, quality=95)
            images.append(filename)
    films = []
    for i, film in enumerate(board["films"]):
        shots = film.get("shots")
        if not (
            isinstance(shots, list)
            and len(shots) == 5
            and all(type(x) is int and 0 <= x < len(images) for x in shots)
        ):
            shots = [(k + i + 1) % max(1, len(images)) for k in range(5)]
        points = film.get("points", [None] * 5)
        shots = [0 if point else shot for shot, point in zip(shots, points)]
        films.append({"lines": film["lines"], "shots": shots, "points": points})
    project = {"brand": board["brand"], "images": images, "hue": hue, "films": films}
    (folder / "project.json").write_text(
        json.dumps(project, ensure_ascii=False, indent=2), encoding="utf8"
    )


def package(stage, folder):
    """Expose a complete batch at once. Keep previous exports usable on failure."""
    batch = uuid.uuid4().hex[:12]
    project = json.loads((stage / "project.json").read_text(encoding="utf8"))
    files = []
    films = []
    for i, title in enumerate(ANGLES, 1):
        stem = f"promo-{i}"
        files.extend(stage / f"{stem}.{ext}" for ext in ("mp4", "srt", "jpg"))
        films.append(
            {"title": title, "hook": project["films"][i - 1]["lines"][0], "stem": stem}
        )
    with ZipFile(stage / "videos.zip", "w") as archive:
        for path in files:
            archive.write(path, path.name)
    with ZipFile(stage / "project.zip", "w") as archive:
        for name in ["project.json", *project["images"]]:
            archive.write(stage / name, name)
        if project.get("clips"):
            archive.write(stage / "capture.mp4", "capture.mp4")
        for name in ("motion.js", "render_trio.py"):
            archive.write(SKILL / "scripts" / name, name)
    dest = folder / f"promos-{batch}"
    stage.rename(dest)
    return {
        "batch": batch,
        "films": films,
        "recording": project.get("recording", ""),
        "clips": len(project.get("clips", [])),
    }


def render(folder, board, paths, progress=None):
    folder.mkdir(parents=True, exist_ok=True)
    # A directory under the task keeps publication on the same filesystem.
    stage = Path(tempfile.mkdtemp(prefix=".render-", dir=folder))
    try:
        prepare(stage, board, paths)
        with subprocess.Popen(
            [sys.executable, str(SKILL / "scripts/render_trio.py"), str(stage)],
            stdout=subprocess.PIPE,
            text=True,
        ) as proc:
            try:
                for line in proc.stdout:
                    if progress and line.strip() in ("1", "2", "3"):
                        progress(int(line))
                if proc.wait():
                    raise RuntimeError("Promo renderer failed")
            finally:
                if proc.poll() is None:
                    proc.kill()
        return package(stage, folder)
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def cut_lists(clips):
    """Place actions on musical beats. Prefer the actual output over site examples."""
    keys = [c["kind"] for c in clips]
    order = list(range(len(keys)))
    actions = [i for i, k in enumerate(keys) if k not in {"scroll", "explore"}]
    visuals = [
        i
        for i, k in enumerate(keys)
        if k in {"detail", "result", "explore", "browse", "scroll", "play"}
    ]
    output = [i for i, k in enumerate(keys) if k in {"detail", "result"}]
    if "type" in keys and "generate" in keys:

        def pick(key, default):
            return keys.index(key) if key in keys else default

        typing = keys.index("type")
        style = pick("style", typing)
        browse = pick("browse", style)
        choose = pick("choose", browse)
        generate = keys.index("generate")
        public = pick("explore", browse)
        reveal = output[0] if output else public
        hero = output[-1] if output else browse
        return [
            [
                [hero],
                [typing],
                [style, browse],
                [choose, generate],
                [reveal, hero] if reveal != hero else [reveal],
            ],
            [
                [typing],
                [style, browse],
                [choose],
                [generate],
                [reveal, hero] if hero != reveal else [reveal],
            ],
            [
                [public],
                [typing],
                [choose],
                [generate, reveal] if len(output) > 1 else [generate],
                [hero],
            ],
        ]
    primary = actions or order
    beauty = visuals or order[::-1]

    def stretch(items):
        return [
            [
                items[
                    round(n * (len(items) - 1) / 4)
                    if len(items) >= 5
                    else n % len(items)
                ]
            ]
            for n in range(5)
        ]

    return [
        [
            [beauty[-1]],
            [primary[0]],
            [primary[len(primary) // 2]],
            [primary[-1]],
            [beauty[0]],
        ],
        stretch(primary if len(primary) >= 4 else order),
        stretch(beauty[1:] + beauty[:1] if len(beauty) >= 4 else order[::-1]),
    ]


def live_board(ask, plan, recording, direction):
    clips = recording["clips"]
    sequences = cut_lists(clips)
    instructions = (SKILL / "references/live.md").read_text(encoding="utf8")
    timelines = [
        [" → ".join(clips[j]["label"] for j in group) for group in seq]
        for seq in sequences
    ]
    request = {
        "product": plan["name"],
        "timelines": timelines,
        "recording": recording["status"],
        "direction": direction,
        "example": next((x["label"] for x in clips if x["kind"] == "type"), ""),
    }
    for _ in range(2):
        out = ask(instructions, request)
        films = out.get("films")
        if (
            isinstance(films, list)
            and len(films) == 3
            and all(
                isinstance(f, dict)
                and isinstance(f.get("lines"), list)
                and len(f["lines"]) == 5
                and all(
                    isinstance(t, str)
                    and 0 < len(t.strip()) <= 48
                    and not re.search(r"免费|无限|免登|[0-9几]秒|https?://|@|[\r\n]", t)
                    for t in f["lines"]
                )
                for f in films
            )
            and len({f["lines"][0] for f in films}) == 3
            and (_ == 1 or len({t for f in films for t in f["lines"]}) >= 13)
        ):
            break
        instructions += "\n上一版格式或内容不符合要求，严格生成三组各五句，15句各不相同，第一组和第三组要写成有画面感的广告语，去掉免费、秒数等未经验证的陈述。"
    else:
        raise ValueError("Invalid recording captions")
    # Frame boundaries, not wall clock estimates. All edits end exactly at 450.
    timings = [
        [0, 60, 165, 255, 330, 450],
        [0, 112, 202, 270, 326, 450],
        [0, 72, 162, 234, 342, 450],
    ]
    assembled = []
    for seq, film, marks in zip(sequences, films, timings):
        edits = []
        for cue, group in enumerate(seq):
            first, last = marks[cue : cue + 2]
            for n, idx in enumerate(group):
                start = first + round((last - first) * n / len(group))
                end = first + round((last - first) * (n + 1) / len(group))
                edit = {"clip": idx, "start": start, "end": end, "cue": cue}
                if clips[idx]["kind"] == "detail" and (cue == 0 or len(group) > 1):
                    edit["in"] = 0.32
                if clips[idx]["kind"] == "generate":
                    edit["out"] = 0.86
                if clips[idx]["kind"] == "type":
                    edit["in"] = 0.14
                edits.append(edit)
        assembled.append({"lines": film["lines"], "cuts": edits, "marks": marks})
    brand = out.get("brand")
    if (
        not isinstance(brand, str)
        or not brand.strip()
        or re.search(r"@|https?://|[\r\n]", brand)
    ):
        brand = plan["name"]
    return {"brand": brand[:42], "films": assembled, "recording": recording}
