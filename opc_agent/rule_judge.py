from __future__ import annotations

import re
from typing import Any

from .config import stable_json_hash
from .text_utils import first_match

OFFLINE_JUDGE_VERSION = "2026-12-19.3"

# 购买意愿通道（独立于痛点+求助）：明确购买动作才给分；“求推荐”不算购买意愿。
STRONG_PURCHASE_PATTERNS = [
    r"怎么买",
    r"哪里买",
    r"在哪买",
    r"哪里能买",
    r"求链接",
    r"求个链接",
    r"有链接吗",
    r"链接发",
    r"购买方式",
    r"怎么购买",
    r"多少钱一个",
    r"下单链接",
    r"我要这个",
    r"想下单",
]
MEDIUM_PURCHASE_PATTERNS = [
    r"可以入手吗",
    r"能买到吗",
    r"哪里能买到",
    r"想买一个",
    r"想入手",
    r"求购买",
]
WEAK_PURCHASE_PATTERNS = [
    r"想买",
    r"打算买",
    r"准备入手",
    r"好想买",
]


SPECIFIC_PAIN_PATTERNS = [
    r"闪退",
    r"卡死",
    r"卡顿",
    r"断网",
    r"连不上",
    r"打不开",
    r"充不进",
    r"没效果",
    r"没用",
    r"被坑",
    r"踩雷",
    r"不退款",
    r"缺货",
    r"封号",
    r"限流",
    r"审核不过",
    r"掉线",
    r"发热",
    r"漏液",
    r"坏了",
    r"质量差",
    r"假货",
    r"售后",
    r"找不到",
    r"不会用",
    r"解决不了",
    r"没解决",
    r"漏水",
    r"漏气",
    r"拧不紧",
]
GENERIC_PAIN_PATTERNS = [
    r"垃圾",
    r"太差",
    r"不行",
    r"不好用",
    r"难用",
    r"有问题",
    r"太贵",
    r"太麻烦",
    r"失望",
    r"无语",
    r"服了",
    r"坑",
]
DETAIL_PATTERNS = [
    r"\d+\s*(?:天|周|个月|月|年|小时|分钟|岁|元|块)",
    r"用了|买了|试了|做了|等了|花了|被坑|踩雷|之前|后来|昨天|今天|上周|上个月|去年|每天|每次|一直|已经",
    r"我是(?:学生|宝妈|宝爸|上班族|做.{0,6})|学生党|宝妈|工作|公司|店铺|孩子|老公|老婆|男朋友|女朋友|预算",
]
STRONG_HELP_PATTERNS = [
    r"求推荐",
    r"求个",
    r"怎么办",
    r"咋办",
    r"怎么解决",
    r"怎么处理",
    r"怎么选",
    r"怎么弄",
    r"怎么调",
    r"如何解决",
    r"有没有.{0,8}(?:推荐|靠谱|好用|人知道|试过)",
    r"有人.{0,6}(?:知道|试过|用过)",
    r"哪里.{0,6}(?:买|找|下载)",
    r"用什么",
    r"请教",
    r"求助",
    r"救命",
    r"推荐一下",
    r"给点建议",
    r"想问问",
    r"想问下",
    r"请问",
    r"值得吗",
    r"靠谱吗",
    r"试过.{0,30}没用",
]
WEAK_HELP_PATTERNS = [
    r"是不是只能",
    r"有人试过吗",
    r"有没有人",
    r"有人用过吗",
    r"是不是.{0,12}(?:不行|没用|坏了)",
]
AGREE_PATTERNS = [
    r"^我也是",
    r"^\+1$",
    r"^同问",
    r"^蹲",
    r"^一样",
    r"^同求",
    r"^我也想知道",
    r"^mark",
    r"^留个眼",
]
CONTEXT_PATTERNS = [
    r"楼上",
    r"回复\s*@",
    r"你说的",
    r"层主",
    r"前面说的",
    r"接上",
    r"接楼上",
]
NATURAL_PATTERNS = [
    r"[啊呀吧呢嘛哈啦哦嗯哇哎哟诶欸吗]",
    r"咋|啥|咋办|我靠|卧槽|真的服了|笑死|救命|坑死|无语|绝了|好家伙",
]
SHILL_PATTERNS = [
    r"强烈推荐",
    r"闭眼入",
    r"必买",
    r"无脑冲",
    r"yyds",
    r"真的绝",
    r"绝绝子",
    r"天花板",
    r"亲测有效",
    r"谁用谁知道",
    r"赶紧冲",
]


def _any(pattern_list: list[str], text: str) -> str | None:
    return first_match(text, pattern_list)


def _purchase_intent(content: str) -> tuple[int, str]:
    strong = _any(STRONG_PURCHASE_PATTERNS, content)
    if strong:
        return 85, strong
    medium = _any(MEDIUM_PURCHASE_PATTERNS, content)
    if medium:
        return 72, medium
    weak = _any(WEAK_PURCHASE_PATTERNS, content)
    if weak:
        return 60, weak
    return 0, ""


class RuleJudge:
    """Conservative deterministic baseline used by offline mode and tests."""

    def __init__(self, rules: dict[str, Any]) -> None:
        self.rules = rules
        self.signature = (
            f"offline:rules-{rules.get('rule_version', 'unknown')}:"
            f"code-{OFFLINE_JUDGE_VERSION}:{stable_json_hash(rules)}"
        )
        self.last_usage: dict[str, Any] | None = None

    def intent(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for item in items:
            content = str(item.get("content") or "")
            specific = _any(SPECIFIC_PAIN_PATTERNS, content)
            generic = _any(GENERIC_PAIN_PATTERNS, content)
            detail = _any(DETAIL_PATTERNS, content)
            has_specific_pain = bool(specific or (generic and detail))
            strong_help = _any(STRONG_HELP_PATTERNS, content)
            weak_help = _any(WEAK_HELP_PATTERNS, content)
            has_help_ask = bool(strong_help or weak_help)
            purchase_score, purchase_quote = _purchase_intent(content)
            agree_only = (
                bool(_any(AGREE_PATTERNS, content.strip()))
                and not has_specific_pain
                and not has_help_ask
                and purchase_score < 55
            )

            if has_specific_pain and has_help_ask:
                if strong_help and specific:
                    score = 90
                elif strong_help:
                    score = 78
                elif specific:
                    score = 66
                else:
                    score = 60
            else:
                score = 0

            pain_quote = content if has_specific_pain else ""
            results.append(
                {
                    "comment_id": item["comment_id"],
                    "has_specific_pain": has_specific_pain,
                    "has_help_ask": has_help_ask,
                    "agree_only": agree_only,
                    "intent_score": score,
                    "pain_quote": pain_quote,
                    "purchase_intent_score": purchase_score,
                    "purchase_quote": purchase_quote if purchase_score >= 55 else "",
                }
            )
        return results

    def real_signals(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for item in items:
            content = str(item.get("content") or "")
            detail_quote = _any(DETAIL_PATTERNS, content)
            personal_detail = bool(detail_quote)
            context_quote = _any(CONTEXT_PATTERNS, content)
            natural_quote = _any(NATURAL_PATTERNS, content)
            shill_quote = None if personal_detail else _any(SHILL_PATTERNS, content)
            results.append(
                {
                    "comment_id": item["comment_id"],
                    "promo": False,
                    "promo_quote": "",
                    "shill": bool(shill_quote),
                    "shill_quote": shill_quote or "",
                    "personal_detail": personal_detail,
                    "personal_detail_quote": detail_quote or "",
                    "context_continuation": bool(context_quote),
                    "context_continuation_quote": context_quote or "",
                    "natural_speech": bool(natural_quote),
                    "natural_quote": natural_quote or "",
                }
            )
        return results

    def profiles(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "profile_id": item["profile_id"],
                "gender": "未知",
                "gender_quote": "",
                "age_group": "未知",
                "age_quote": "",
                "occupation": "未知",
                "occupation_quote": "",
            }
            for item in items
        ]
