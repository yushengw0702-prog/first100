from __future__ import annotations

import re
import unicodedata
from typing import Iterable


def normalize_for_similarity(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    chars: list[str] = []
    for char in text:
        category = unicodedata.category(char)
        if char.isspace() or category.startswith("P") or category.startswith("S"):
            continue
        chars.append(char)
    return "".join(chars)


def normalize_for_quote(text: str) -> str:
    return normalize_for_similarity(text or "")


def quote_grounded(quote: str, content: str, literal: bool = False) -> bool:
    quote = (quote or "").strip()
    if not quote or not content:
        return False
    if literal:
        return quote in content
    norm_quote = normalize_for_quote(quote)
    norm_content = normalize_for_quote(content)
    return bool(norm_quote) and norm_quote in norm_content


def shingle_set(normalized: str, k: int = 3) -> set[str]:
    if not normalized:
        return set()
    if len(normalized) <= k:
        return {normalized}
    return {normalized[index : index + k] for index in range(len(normalized) - k + 1)}


def jaccard(left: Iterable[str], right: Iterable[str]) -> float:
    left_set = set(left)
    right_set = set(right)
    if not left_set or not right_set:
        return 0.0
    return len(left_set & right_set) / len(left_set | right_set)


def first_match(text: str, patterns: Iterable[str], flags: int = re.IGNORECASE) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, text or "", flags)
        if match:
            return match.group(0)
    return None
