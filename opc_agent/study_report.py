"""Turn anonymized submissions into a report with resolvable citations."""

import re
from collections import Counter
from typing import Literal

from pydantic import BaseModel, Field

from . import study_replay


class Theme(BaseModel):
    label: str
    refs: list[str]


class Finding(BaseModel):
    topic: str
    claim: str
    reason: str
    refs: list[str]
    limit: str


class Recommendation(BaseModel):
    title: str
    change: str
    basis: str
    metrics: list[str]
    refs: list[str]


class Report(BaseModel):
    title: str
    findings: list[Finding]
    preferences: list[Theme] = Field(default_factory=list)
    barriers: list[Theme] = Field(default_factory=list)
    interest: list[str] = Field(default_factory=list)
    recommendations: list[Recommendation]
    unknown: str
    decision: str
    action: Literal["continue", "clarify", "stop"]
    why: str
    probe: str = ""


INSTRUCTION = """分析本轮产品研究，返回中文 JSON。只使用本轮 evidence 作为证据，上一轮仅用于理解背景。
video 仅含从受访者授权录屏计算的位置线索。视频片段只能引用该人实际提供的 P01:v1 等编号。
有视频时结合时间点与该人的回答，单列一项行为与自述的对照，引用对应视频和访谈。若没有相关回答或片段，说明缺口。
只有来源是网站上报或人工确认时才可描述为操作。画面变化可能是悬停、动画、滚动或加载，不可断言点击、完成、成功或意图。低变化不等于犹豫。不要根据区域名称补造功能。
每条引用必须用给定原始编号，如 P01:2 表示第2条回答，P01:0 仅指该人的事件、用时和自述任务结果。
不要写引语，系统根据引用显示原文。必须区分观察、自述、推断和未知，指出反例。不能把计划、提问内容当事实。
seconds 只代表外层体验时长，进入访谈不等于离站。events 是外层记录。steps 是产品主动上报的阶段，
start 试玩、change 修改、save 保存、inspect 查看定制说明、export 导出、order 下单。未上报不代表没做。
不推测未记录的点击、加载情况或支付。未勾选复测不表示拒绝，不由复测推断购买。歧义或转写疑点保留为待澄清。
逐条评估假设，证据不足时说明缺口，不外推市场。访谈主题仅编码明确的回答，缺失留空数组，兴趣不代表行动。
{"title":"不超过32字的主要发现","findings":[{"topic":"短主题或假设编号","claim":"一句判断","reason":"依据及反例","refs":["P01:1"],"limit":"该证据无法说明什么"}],
"preferences":[{"label":"明确首选的产品造型或功能，按人单选","refs":["P01:1"]}],
"barriers":[{"label":"明确表达的阻碍，可多选","refs":["P01:2"]}],
"interest":["明确表示想进一步定制或使用的回答编号"],
"recommendations":[{"title":"行动标题","change":"具体修改或补证方案","basis":"依据","refs":["P01:1"],"metrics":["可验证指标一","可验证指标二"]}],
"unknown":"仍未验证的问题","decision":"优先方案","action":"continue 或 clarify 或 stop","why":"对照停止条件和样本量，解释继续、追问或暂停的理由","probe":"下一位也能回答的中立追问，不假设有相同经历，无需时留空"}。
按阻碍与成本排序，尽量给出三项有依据的迭代建议。证据少时优先建议查证。
面向产品负责人直接写结果。每项只写一两句话，编号只放在 refs，正文不用编号、代码字段或英文术语。
回答完体验任务进入访谈是正常流程。严禁称之为离站、退出、放弃或流失。部分完成必须保留原分类。
没有站内步骤时，无法计算站内保存率，不可据此宣称触发停止标准。追问一句，适合所有参与者。
每项发现优先引用最相关的原话，再引用记录。decision 必须是中文建议。
后续追问和改进建议面向不同的新参与者，禁止要求新人解释其他人的话或重复别人的经历。"""


def summary(rows):
    return {
        "n": len(rows),
        "complete": sum(r["outcome"] == "完成" for r in rows),
        "again": sum(bool(r.get("again")) for r in rows),
    }


def analyze(ask, study):
    rows = study["results"]
    evidence = []
    valid = set()
    for row in rows:
        pid = row["id"]
        record = {
            k: row[k] for k in ("outcome", "seconds", "events", "steps") if k in row
        }
        record["ref"] = pid + ":0"
        valid.add(record["ref"])
        replay = study_replay.evidence(pid, study.get("replays", {}).get(pid))
        if replay:
            record["video"] = replay
            valid.update(x["ref"] for x in replay["片段"])
        record["answers"] = []
        for i, answer in enumerate(row["answers"], 1):
            ref = f"{pid}:{i}"
            valid.add(ref)
            record["answers"].append({"ref": ref, "q": answer["q"], "a": answer["a"]})
        evidence.append(record)
    raw = ask(
        INSTRUCTION,
        {
            "plan": study["plan"],
            "evidence": evidence,
            "previous": study.get("previous"),
        },
    )
    report = Report.model_validate(raw).model_dump()

    def citations(refs, interview_only=False):
        return list(
            dict.fromkeys(
                ref
                for ref in refs
                if ref in valid
                and not (interview_only and (ref.endswith(":0") or ":v" in ref))
            )
        )

    for key in ("findings", "recommendations", "preferences", "barriers"):
        for item in report[key]:
            refs = citations(item["refs"], key in ("preferences", "barriers"))
            item.update(
                refs=refs, ids=list(dict.fromkeys(ref.split(":")[0] for ref in refs))
            )
        report[key] = [item for item in report[key] if item["refs"]]
    if not report["findings"]:
        raise ValueError("No verifiable findings")
    # Ambiguous first choices are excluded from the single-choice distribution.
    counts = Counter(pid for item in report["preferences"] for pid in item["ids"])
    for item in report["preferences"]:
        item["ids"] = [pid for pid in item["ids"] if counts[pid] == 1]
        item["refs"] = [ref for ref in item["refs"] if ref.split(":")[0] in item["ids"]]
    report["preferences"] = [item for item in report["preferences"] if item["ids"]]
    if len(rows) == 1 and not rows[0].get("steps") and not evidence[0].get("video"):
        report["title"] = f"首位受访者自述{rows[0]['outcome']}，站内操作仍待核实"
    if report["decision"].strip().lower() in {"continue", "clarify", "stop", ""}:
        report["decision"] = next(
            (x["title"] for x in report["recommendations"]), report["why"]
        )
    if re.search(r"你(刚才|之前)?(提到|说过|说的|说了|表示)|刚才你说", report["probe"]):
        report["probe"] = "这次体验中，哪一处最影响你的感受？"
    report.update(interest=citations(report["interest"], True), **summary(rows))
    return report
