from __future__ import annotations

import html
import json
import os
import re
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any


class PublishError(RuntimeError):
    pass


ALLOWED_EXTRA_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".srt", ".md", ".txt"}
PUBLIC_MEDIA_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".webm", ".srt"}


def _slugify(value: str) -> str:
    raw = str(value or "").strip().lower()
    if not raw:
        return ""
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,60}", raw):
        raise PublishError("slug 只能使用小写字母、数字、连字符和下划线（1-60 位），例如 mellow-cream。")
    return raw


def _pick_assets(launch_dir: Path) -> dict[str, Path]:
    if not launch_dir.is_dir():
        raise PublishError(f"素材目录不存在：{launch_dir}")
    assets: dict[str, Path] = {}
    video = launch_dir / "promo-30s-1080x1440.mp4"
    if not video.is_file():
        candidates = sorted(launch_dir.glob("*.mp4"))
        video = candidates[0] if candidates else Path()
    if not video.is_file():
        raise PublishError("素材目录里缺少 MP4 成片；请先生成宣传视频。")
    assets["video"] = video
    for key, name in (
        ("poster_3x4", "poster-1080x1440.png"),
        ("poster_square", "poster-square-1080.png"),
        ("cover", "cover.png"),
        ("subtitles", "subtitles.srt"),
    ):
        candidate = launch_dir / name
        if candidate.is_file():
            assets[key] = candidate
    if "poster_3x4" not in assets and "poster_square" not in assets:
        raise PublishError("素材目录里缺少海报 PNG；请先生成海报。")
    return assets


def _copy_asset(source: Path, destination: Path) -> None:
    if source.suffix.lower() not in PUBLIC_MEDIA_SUFFIXES:
        raise PublishError(f"不支持的公开素材类型：{source.suffix}")
    if source.stat().st_size > 120 * 1024 * 1024:
        raise PublishError(f"素材过大（>120MB）：{source.name}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def _public_page_html(
    *,
    title: str,
    public_copy: str,
    assets: dict[str, str],
    platform_note: str,
) -> str:
    escaped_title = html.escape(title or "Launch")
    paragraphs = "".join(
        f"<p>{html.escape(part.strip())}</p>"
        for part in re.split(r"\n{2,}", public_copy or "")
        if part.strip()
    )
    if not paragraphs:
        paragraphs = "<p>这是一份公开产品首发素材页。</p>"
    video_src = html.escape(assets["video"])
    poster_src = html.escape(assets["poster"])
    subtitles_src = html.escape(assets["subtitles"]) if "subtitles" in assets else ""
    subtitle_link = (
        f'<p><a href="{subtitles_src}">下载字幕 SRT</a></p>' if subtitles_src else ""
    )
    extra_gallery = []
    for key in ("poster_square", "extra_1", "extra_2", "extra_3"):
        if key in assets:
            extra_gallery.append(
                f'<figure><img src="{html.escape(assets[key])}" alt="{html.escape(key)}" loading="lazy"></figure>'
            )
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escaped_title}</title>
  <style>
    :root {{ color-scheme: light; --ink:#10201c; --muted:#556259; --paper:#f8f4eb; --card:#fffdf8; --accent:#e8ffc7; }}
    * {{ box-sizing: border-box; }}
    body {{ margin:0; font-family:"Microsoft YaHei","PingFang SC","Segoe UI",sans-serif; color:var(--ink); background:linear-gradient(160deg, var(--paper), #eee5d4); }}
    main {{ max-width: 980px; margin: 0 auto; padding: 48px 24px 80px; }}
    .kicker {{ display:inline-block; padding:8px 16px; border-radius:999px; background:var(--ink); color:#fff; font-size:13px; letter-spacing:.08em; }}
    h1 {{ font-size: clamp(30px, 5vw, 56px); line-height:1.15; margin: 22px 0 16px; letter-spacing:-.03em; }}
    .copy p {{ font-size: 18px; line-height: 1.75; color: var(--muted); max-width: 720px; }}
    .hero {{ display:grid; grid-template-columns: minmax(0, 1.15fr) minmax(240px, .85fr); gap: 28px; margin-top: 34px; align-items:start; }}
    @media (max-width: 760px) {{ .hero {{ grid-template-columns: 1fr; }} }}
    .video-card {{ background:var(--card); border-radius:26px; padding:14px; box-shadow:0 24px 70px rgba(16,32,28,.16); }}
    video {{ width:100%; display:block; border-radius:16px; background:#000; aspect-ratio:3/4; }}
    .poster-card {{ background:var(--card); border-radius:26px; padding:14px; box-shadow:0 24px 70px rgba(16,32,28,.12); }}
    .poster-card img {{ width:100%; display:block; border-radius:16px; }}
    .downloads {{ margin-top:32px; display:flex; flex-wrap:wrap; gap:12px; }}
    .downloads a {{ display:inline-flex; align-items:center; padding:14px 22px; border-radius:999px; background:var(--ink); color:#c9f06b; text-decoration:none; font-weight:700; }}
    .downloads a.secondary {{ background:var(--card); color:var(--ink); border:1px solid rgba(16,32,28,.15); }}
    .gallery {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap:18px; margin-top:28px; }}
    figure {{ margin:0; background:var(--card); padding:10px; border-radius:18px; }}
    figure img {{ width:100%; display:block; border-radius:12px; }}
    footer {{ margin-top:44px; color:var(--muted); font-size:13px; line-height:1.7; }}
  </style>
</head>
<body>
  <main>
    <span class="kicker">LAUNCH KIT · 公开素材页</span>
    <h1>{escaped_title}</h1>
    <div class="copy">{paragraphs}</div>
    <section class="hero">
      <div class="video-card">
        <video controls playsinline preload="metadata" poster="{poster_src}">
          <source src="{video_src}" type="video/mp4">
          当前浏览器不支持内嵌视频，请下载 MP4 观看。
        </video>
      </div>
      <div class="poster-card">
        <img src="{poster_src}" alt="产品海报">
      </div>
    </section>
    <div class="downloads">
      <a href="{video_src}" target="_blank" rel="noopener">下载视频 MP4</a>
      <a href="{poster_src}" target="_blank" rel="noopener" class="secondary">下载海报</a>
      <a href="public-launch-kit.zip" class="secondary">下载公开素材包 ZIP</a>
      {subtitle_link}
    </div>
    <section class="gallery">{''.join(extra_gallery)}</section>
    <footer>
      <div>发布平台：{html.escape(platform_note)}</div>
      <div>本页由 OPC 助理根据已确认的产品资料生成；仅包含公开素材，不包含内部确认单或私有数据。请人工核对文案、权益与限制。</div>
      <div>发布时间：{html.escape(datetime.now().astimezone().isoformat(timespec="seconds"))}</div>
    </footer>
  </main>
</body>
</html>
"""


def publish_launch_kit(
    *,
    project_root: Path,
    launch_dir: Path,
    slug: str,
    title: str,
    public_copy: str,
    authorization_quote: str,
    platform_note: str = "站内公开页（未自动发布到第三方社交账号）",
    extra_assets: list[Path] | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    quote = str(authorization_quote or "").strip()
    if not quote:
        raise PublishError(
            "发布前必须取得用户明确授权：请先展示将要公开的素材、文案和目标页面，"
            "取得同意后再把用户授权原话传入 authorization_quote。"
        )
    slug = _slugify(slug)
    if not slug:
        raise PublishError("缺少公开页 slug。")
    project_root = Path(project_root)
    launch_dir = Path(launch_dir)
    published_root = project_root / "runs" / "published"
    published_root.mkdir(parents=True, exist_ok=True)
    output_dir = published_root / slug
    if output_dir.exists() and not overwrite:
        raise PublishError(
            f"公开页 {slug} 已存在；如确认要更新公开内容，请在再次取得授权后传 overwrite=true，或换一个 slug。"
        )
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    picks = _pick_assets(launch_dir)
    assets: dict[str, str] = {}
    copied: list[Path] = []

    for key, source in picks.items():
        destination = output_dir / source.name
        _copy_asset(source, destination)
        copied.append(destination)
        if key == "poster_3x4":
            assets["poster"] = source.name
        elif key == "video":
            assets["video"] = source.name
        elif key == "subtitles":
            assets["subtitles"] = source.name
        elif key == "poster_square":
            assets["poster_square"] = source.name
        elif key == "cover":
            assets["cover"] = source.name
    if "poster" not in assets:
        assets["poster"] = assets.get("poster_square", "cover.png")

    extra_sources = list(extra_assets or [])
    extra_index = 0
    for raw in extra_sources:
        source = Path(raw)
        if not source.is_file():
            raise PublishError(f"公开附加素材不存在：{raw}")
        if source.suffix.lower() not in ALLOWED_EXTRA_SUFFIXES:
            raise PublishError(f"不支持的额外素材类型：{source.suffix}")
        if source.stat().st_size > 120 * 1024 * 1024:
            raise PublishError("额外素材过大（>120MB）。")
        extra_index += 1
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "-", source.name).strip("-") or f"extra-{extra_index}"
        destination = output_dir / f"extra-{extra_index}-{safe_name}"
        shutil.copy2(source, destination)
        copied.append(destination)
        if source.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"} and extra_index <= 3:
            assets[f"extra_{extra_index}"] = destination.name

    copy_path = output_dir / "public-copy.md"
    copy_path.write_text(f"# {title}\n\n{public_copy.strip()}\n", encoding="utf-8")
    copied.append(copy_path)
    page_path = output_dir / "index.html"
    page_path.write_text(
        _public_page_html(
            title=title,
            public_copy=public_copy,
            assets=assets,
            platform_note=platform_note,
        ),
        encoding="utf-8",
    )
    copied.append(page_path)

    public_manifest = {
        "kind": "public_launch_kit",
        "slug": slug,
        "title": title,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "platform_note": platform_note,
        "assets": assets,
        "files": [path.name for path in copied],
        "public_copy": public_copy,
        "authorization_recorded": True,
        "source_launch_dir": launch_dir.name,
        "note": "仅包含公开素材；内部确认单、Remotion 工程与授权原话未放入公开目录。",
    }
    public_manifest_path = output_dir / "public-manifest.json"
    public_manifest_path.write_text(json.dumps(public_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    copied.append(public_manifest_path)

    zip_path = output_dir / "public-launch-kit.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in copied:
            if path.name == zip_path.name:
                continue
            zf.write(path, path.name)

    records_dir = project_root / "runs" / "publish_records"
    records_dir.mkdir(parents=True, exist_ok=True)
    record_path = records_dir / f"{slug}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    record_path.write_text(
        json.dumps(
            {
                "slug": slug,
                "title": title,
                "authorization_quote": quote,
                "public_copy": public_copy,
                "launch_dir": str(launch_dir),
                "output_dir": str(output_dir),
                "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "platform_note": platform_note,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    base_url = os.getenv("PUBLIC_BASE_URL", "http://127.0.0.1:8787").rstrip("/")
    page_url = f"/published/{slug}/index.html"
    return {
        "slug": slug,
        "page_path": str(page_path),
        "page_url": page_url,
        "absolute_url": f"{base_url}{page_url}",
        "zip_path": str(zip_path),
        "zip_url": f"/published/{slug}/public-launch-kit.zip",
        "public_dir": str(output_dir),
        "manifest_path": str(public_manifest_path),
        "record_path": str(record_path),
        "files": [path.name for path in copied] + [zip_path.name],
        "authorization_recorded": True,
        "platform_note": platform_note,
        "note": (
            "已生成站内公开素材页和公开素材包，并记录授权原话。"
            "不会自动登录、注册或发布到抖音/小红书/Facebook 等第三方账号；"
            "第三方发布仍需人工在对应账号完成，或另行接入有授权的平台 API。"
        ),
    }
