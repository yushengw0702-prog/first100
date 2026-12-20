from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any

from .text_utils import jaccard, normalize_for_similarity, shingle_set


class UnionFind:
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))

    def find(self, item: int) -> int:
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, left: int, right: int) -> None:
        root_left = self.find(left)
        root_right = self.find(right)
        if root_left != root_right:
            self.parent[root_right] = root_left


def promo_matches(content: str, rules: dict[str, Any]) -> list[str]:
    matches: list[str] = []
    for pattern in rules["real_signals"].get("promo_patterns", []):
        for match in re.finditer(pattern, content or "", flags=re.IGNORECASE):
            value = match.group(0)
            if value not in matches:
                matches.append(value)
    return matches


def machine_nickname_match(nickname: str | None, rules: dict[str, Any]) -> str | None:
    if nickname is None:
        return None
    value = nickname.strip()
    if not value:
        return None
    signal_rules = rules["real_signals"]
    for pattern in signal_rules.get("default_nickname_patterns", []):
        if re.fullmatch(pattern, value, flags=re.IGNORECASE):
            return "default_nickname"
    pure_digits = signal_rules.get("pure_digits_regex")
    if pure_digits and re.fullmatch(pure_digits, value):
        return "pure_digits"
    random_alnum = signal_rules.get("random_alnum_regex")
    if random_alnum and re.fullmatch(random_alnum, value):
        return "random_alnum"
    return None


def _exact_duplicate_groups(
    comments: list[dict[str, Any]],
    min_chars: int,
) -> dict[str, list[int]]:
    groups: dict[str, list[int]] = defaultdict(list)
    for index, comment in enumerate(comments):
        normalized = normalize_for_similarity(str(comment.get("content") or ""))
        if len(normalized) >= min_chars:
            groups[normalized].append(index)
    return groups


def compute_duplicate_signals(
    comments: list[dict[str, Any]],
    rules: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Compare only the comments that reached the real-person scoring stage."""
    signal_rules = rules["real_signals"]
    min_chars = int(signal_rules.get("duplicate_min_chars", 8))
    duplicate_threshold = float(signal_rules.get("duplicate_similarity", 0.85))
    same_user_threshold = float(signal_rules.get("same_user_similarity", 0.85))
    min_same_user_comments = int(signal_rules.get("same_user_spam_min_comments", 2))
    max_shingle_df = int(signal_rules.get("max_shingle_df", 200))
    max_candidates = int(signal_rules.get("max_near_candidates", 2000))

    result: dict[str, dict[str, Any]] = {
        str(comment["comment_id"]): {
            "duplicate_text": False,
            "duplicate_with": [],
            "same_user_spam": False,
            "same_user_group_size": 0,
        }
        for comment in comments
    }
    normalized = [normalize_for_similarity(str(comment.get("content") or "")) for comment in comments]
    users = [str(comment.get("user_id") or "") for comment in comments]
    comment_ids = [str(comment["comment_id"]) for comment in comments]

    same_user_union = UnionFind(len(comments))
    duplicate_pairs: set[tuple[int, int]] = set()

    exact_groups = _exact_duplicate_groups(comments, min_chars)
    for group in exact_groups.values():
        if len(group) < 2:
            continue
        distinct_users = {users[index] for index in group}
        if len(distinct_users) > 1:
            for index in group:
                for other in group:
                    if other != index and users[other] != users[index]:
                        duplicate_pairs.add(tuple(sorted((index, other))))
        for index in group:
            for other in group:
                if other > index and users[other] == users[index]:
                    same_user_union.union(index, other)

    eligible = [index for index, text in enumerate(normalized) if len(text) >= min_chars]
    shingle_sets: dict[int, set[str]] = {
        index: shingle_set(normalized[index]) for index in eligible
    }
    df: Counter[str] = Counter()
    for index in eligible:
        df.update(shingle_sets[index])
    inverted_index: dict[str, list[int]] = defaultdict(list)
    for index in eligible:
        candidates: set[int] = set()
        for shingle in shingle_sets[index]:
            if df[shingle] <= max_shingle_df:
                candidates.update(inverted_index.get(shingle, ()))
        if len(candidates) > max_candidates:
            candidates = set(sorted(candidates)[:max_candidates])
        for other in candidates:
            if other >= index:
                continue
            if normalized[index] == normalized[other]:
                continue
            similarity = jaccard(shingle_sets[index], shingle_sets[other])
            if similarity >= (same_user_threshold if users[index] == users[other] else duplicate_threshold):
                if users[index] == users[other]:
                    same_user_union.union(index, other)
                else:
                    duplicate_pairs.add((other, index))
        for shingle in shingle_sets[index]:
            if df[shingle] <= max_shingle_df:
                inverted_index[shingle].append(index)

    for left, right in duplicate_pairs:
        result[comment_ids[left]]["duplicate_text"] = True
        result[comment_ids[right]]["duplicate_text"] = True
        result[comment_ids[left]]["duplicate_with"].append(comment_ids[right])
        result[comment_ids[right]]["duplicate_with"].append(comment_ids[left])

    components: dict[int, list[int]] = defaultdict(list)
    for index in eligible:
        components[same_user_union.find(index)].append(index)
    for member_indices in components.values():
        if len(member_indices) >= min_same_user_comments:
            user_ids = {users[index] for index in member_indices}
            if len(user_ids) != 1:
                continue
            for index in member_indices:
                result[comment_ids[index]]["same_user_spam"] = True
                result[comment_ids[index]]["same_user_group_size"] = len(member_indices)

    for item in result.values():
        item["duplicate_with"] = sorted(set(item["duplicate_with"]))
    return result


LABELS = {
    "promo": "引流话术",
    "duplicate_text": "重复文案",
    "same_user_spam": "同号刷屏",
    "shill": "疑似托话术",
    "machine_nickname": "机器昵称",
    "personal_detail": "个人细节",
    "context_continuation": "承接上下文",
    "natural_speech": "自然口语",
}

ORDER = [
    "promo",
    "duplicate_text",
    "same_user_spam",
    "shill",
    "machine_nickname",
    "personal_detail",
    "context_continuation",
    "natural_speech",
]


def _display_quote(quote: str) -> str:
    return re.sub(r"\s+", " ", quote or "").strip()


def build_reason(
    content: str,
    pain_quote: str | None,
    applied: list[dict[str, Any]],
    real_score: int,
) -> str:
    quote = pain_quote if pain_quote and pain_quote in content else content
    quote = _display_quote(quote)
    if len(quote) > 120:
        quote = quote[:120] + "…"
    label = "痛点原文" if pain_quote and pain_quote in content else "评论原文"
    parts = [f"{label}：“{quote}”", "命中意愿闸门（具体痛点 + 求助）"]
    bonuses = [f"{item['label']}(+{item['points']})" for item in applied if item["points"] > 0]
    penalties = [f"{item['label']}(-{abs(item['points'])})" for item in applied if item["points"] < 0]
    if bonuses:
        parts.append("加分：" + "、".join(bonuses))
    if penalties:
        parts.append("扣分：" + "、".join(penalties))
    if not bonuses and not penalties:
        parts.append("无加分/扣分项")
    parts.append(f"真人分{real_score}")
    return "；".join(parts) + "。"


def build_real_score(
    comment: dict[str, Any],
    deterministic: dict[str, Any],
    llm_signals: dict[str, Any],
    rules: dict[str, Any],
) -> dict[str, Any]:
    scoring_rules = rules["scoring"]
    score = int(scoring_rules["real_start"])
    applied: list[dict[str, Any]] = []

    signals: dict[str, bool] = {
        "promo": bool(deterministic.get("promo_matches")) or bool(llm_signals.get("promo")),
        "duplicate_text": bool(deterministic.get("duplicate_text")),
        "same_user_spam": bool(deterministic.get("same_user_spam")),
        "shill": bool(llm_signals.get("shill")),
        "machine_nickname": bool(deterministic.get("machine_nickname")),
        "personal_detail": bool(llm_signals.get("personal_detail")),
        "context_continuation": bool(llm_signals.get("context_continuation")),
        "natural_speech": bool(llm_signals.get("natural_speech")),
    }
    penalties = scoring_rules["penalties"]
    bonuses = scoring_rules["bonuses"]
    for signal in ORDER:
        if not signals[signal]:
            continue
        if signal in penalties:
            points = int(penalties[signal])
            score -= points
            applied.append({"signal": signal, "label": LABELS[signal], "points": -points})
        elif signal in bonuses:
            points = int(bonuses[signal])
            score += points
            applied.append({"signal": signal, "label": LABELS[signal], "points": points})

    score = max(0, min(100, score))
    reason = build_reason(
        str(comment.get("content") or ""),
        comment.get("pain_quote") or "",
        applied,
        score,
    )
    return {
        "signals": signals,
        "applied": applied,
        "real_score": score,
        "reason": reason,
        "promo_matches": list(deterministic.get("promo_matches", [])),
        "machine_nickname_rule": deterministic.get("machine_nickname_rule"),
        "duplicate_with": deterministic.get("duplicate_with", []),
        "same_user_group_size": deterministic.get("same_user_group_size", 0),
    }


def compute_deterministic_signals(
    comments: list[dict[str, Any]],
    rules: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    duplicate_map = compute_duplicate_signals(comments, rules)
    result: dict[str, dict[str, Any]] = {}
    for index, comment in enumerate(comments):
        comment_id = str(comment["comment_id"])
        matches = promo_matches(str(comment.get("content") or ""), rules)
        nickname_rule = machine_nickname_match(comment.get("nickname"), rules)
        duplicate = duplicate_map.get(comment_id, {})
        result[comment_id] = {
            "promo_matches": matches,
            "machine_nickname": nickname_rule is not None,
            "machine_nickname_rule": nickname_rule,
            "duplicate_text": bool(duplicate.get("duplicate_text")),
            "duplicate_with": duplicate.get("duplicate_with", []),
            "same_user_spam": bool(duplicate.get("same_user_spam")),
            "same_user_group_size": duplicate.get("same_user_group_size", 0),
            "comment_index": index,
        }
    return result
