from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"
DEFAULT_RULES_PATH = PROJECT_ROOT / "config" / "rules.json"
DEFAULT_WEIGHTS_PATH = PROJECT_ROOT / "config" / "weights.json"
DEFAULT_WEIGHTS_HISTORY_PATH = PROJECT_ROOT / "config" / "weights_history.jsonl"
DEFAULT_BRAND_PATH = PROJECT_ROOT / "config" / "brand.json"

# 平台专属权重：抖音沿用 weights.json（v2），小红书用单独的一份（2026-12-19 复核）。
PLATFORM_WEIGHTS_ALIASES = {"xhs": "xiaohongshu", "dy": "douyin"}


def weights_path_for_platform(platform: str) -> Path:
    """返回平台专属权重文件；douyin 默认用 weights.json，其它平台用 weights_<platform>.json。"""
    key = PLATFORM_WEIGHTS_ALIASES.get(platform.strip().lower(), platform.strip().lower())
    if key == "douyin":
        return DEFAULT_WEIGHTS_PATH
    candidate = PROJECT_ROOT / "config" / f"weights_{key}.json"
    if not candidate.exists():
        raise FileNotFoundError(f"没有平台 {platform!r} 的权重文件：{candidate}")
    return candidate


def load_env_file(path: Path | None = None) -> None:
    path = path or DEFAULT_ENV_PATH
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_rules(path: Path | None = None) -> dict[str, Any]:
    return load_json(path or DEFAULT_RULES_PATH)


def load_weights(path: Path | None = None, platform: str | None = None) -> dict[str, Any]:
    if path is not None and platform:
        raise ValueError("path 与 platform 不能同时指定")
    resolved = path or (weights_path_for_platform(platform) if platform else DEFAULT_WEIGHTS_PATH)
    weights = load_json(resolved)
    total = sum(float(weights["weights"][name]) for name in ("intent", "real", "freshness"))
    if abs(total - 1.0) > 1e-6:
        raise ValueError(f"权重之和必须为 1，当前为 {total}")
    if weights["tiers"]["A"] < weights["tiers"]["B"]:
        raise ValueError("分档阈值必须满足 A >= B")
    return weights


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def json_safe(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, set):
        return sorted(value)
    return value


def stable_json_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=json_safe)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
