from __future__ import annotations

import re
from typing import Any

from .config import stable_json_hash
from .text_utils import quote_grounded

OFFLINE_DRAFT_VERSION = "2026-12-19.2"


def _reference_quote(content: str, pain_quote: str, limit: int = 60) -> str:
    candidate = pain_quote if pain_quote and quote_grounded(pain_quote, content) else content
    return candidate[:limit] if candidate else ""


class RuleDraftJudge:
    """A deterministic template baseline; useful offline and for tests."""

    def __init__(self, brand_profile: dict[str, Any]) -> None:
        self.brand_profile = brand_profile
        self.signature = (
            f"offline-draft:{OFFLINE_DRAFT_VERSION}:brand-{stable_json_hash(brand_profile)}"
        )
        self.last_usage: dict[str, Any] | None = None

    def draft(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        brand = self.brand_profile
        brand_name = str(brand.get("brand_name") or "").strip()
        offer = str(brand.get("offer") or "").strip()
        cta = str(brand.get("cta") or "").strip()
        results: list[dict[str, Any]] = []
        for item in items:
            content = str(item.get("content") or "")
            reference_quote = _reference_quote(content, str(item.get("pain_quote") or ""))
            display_quote = re.sub(r"\s+", " ", reference_quote).strip()
            public_profile = str(item.get("source_kind") or "") == "public_profile"
            intro = "看到你的公开主页/作品提到" if public_profile else "看到你说"
            message = f"{intro}“{display_quote}”，我这边是{brand_name}，{offer}。{cta}"
            if len(message) > 240:
                message = f"{intro}“{display_quote}”，{offer}。{cta}"
            while len(message) > 240 and len(display_quote) > 12:
                display_quote = display_quote[:-6]
                message = f"{intro}“{display_quote}”，{offer}。{cta}"
            if len(message) > 240:
                message = message[:239] + "…"
            results.append(
                {
                    "draft_id": item["draft_id"],
                    "message": message.strip(),
                    "reference_quote": reference_quote,
                    "why": (
                        "离线模板：引用公开主页/作品信息、说明可提供的帮助、用低压力问题收尾；发送前请人工改写。"
                        if public_profile
                        else "离线模板：引用评论痛点、说明可提供的帮助、用低压力问题收尾；发送前请人工改写。"
                    ),
                }
            )
        return results
