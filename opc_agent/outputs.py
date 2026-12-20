from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Iterable

MAIN_FIELDS: list[tuple[str, str]] = [
    ("user_id", "user_id"),
    ("nickname", "昵称"),
    ("content", "评论原文"),
    ("comment_date", "评论日期"),
    ("source_url", "来源链接"),
    ("intent_score", "意愿分"),
    ("real_score", "真人分"),
    ("freshness", "新鲜度"),
    ("composite_score", "综合分"),
    ("tier", "档位"),
    ("gender", "性别"),
    ("age_group", "年龄段"),
    ("occupation", "职业"),
    ("ip_location", "IP 属地"),
    ("reason", "判定理由"),
]
BACKUP_FIELDS: list[tuple[str, str]] = [
    ("user_id", "user_id"),
    ("nickname", "昵称"),
    ("content", "评论原文"),
    ("comment_date", "评论日期"),
]


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _csv_value(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.2f}"
    return value


def write_csv(path: Path, rows: Iterable[dict[str, Any]], fields: list[tuple[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=[label for _, label in fields], lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({label: _csv_value(row.get(key)) for key, label in fields})


def write_main_outputs(out_dir: Path, rows: list[dict[str, Any]]) -> None:
    write_csv(out_dir / "main_list.csv", rows, MAIN_FIELDS)
    write_jsonl(out_dir / "main_list.jsonl", rows)


def write_backup_outputs(out_dir: Path, backup_rows: list[dict[str, Any]]) -> None:
    write_csv(out_dir / "backup_pool.csv", backup_rows, BACKUP_FIELDS)
    write_jsonl(
        out_dir / "backup_pool.jsonl",
        [
            {
                "user_id": row.get("user_id"),
                "nickname": row.get("nickname"),
                "content": row.get("content"),
                "comment_date": row.get("comment_date"),
            }
            for row in backup_rows
        ],
    )


def write_review_outputs(out_dir: Path, rows: list[dict[str, Any]]) -> None:
    fields = MAIN_FIELDS + [("review_status", "复核状态"), ("review_note", "复核备注")]
    prepared = []
    for row in rows:
        item = dict(row)
        item["review_status"] = item.get("review_status") or "待人工复核"
        item["review_note"] = item.get("review_note") or ""
        prepared.append(item)
    write_csv(out_dir / "review_list.csv", prepared, fields)


def _md(value: Any) -> str:
    text = "" if value is None else str(value)
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def _md_table(headers: list[str], rows: list[list[Any]]) -> list[str]:
    lines = [
        "| " + " | ".join(_md(header) for header in headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(_md(cell) for cell in row) + " |")
    return lines


def write_report(
    path: Path,
    meta: dict[str, Any],
    funnel: dict[str, Any],
    main_rows: list[dict[str, Any]],
    backup_rows: list[dict[str, Any]],
    top_n: int = 20,
) -> None:
    lines: list[str] = ["# 评论线索筛选报告", ""]
    lines.append("## 运行信息")
    lines.append("")
    lines += _md_table(
        ["项目", "值"],
        [
            ["输入文件", meta.get("input_path")],
            ["筛选当天", meta.get("today")],
            ["运行模式", meta.get("mode")],
            ["判定器", meta.get("judge_signature")],
            ["模型", meta.get("model") or "（offline / 不适用）"],
            ["批大小", meta.get("batch_size")],
            ["规则版本", meta.get("rules_version")],
            ["权重版本", meta.get("weights_version")],
            ["权重依据", meta.get("weights_basis")],
        ],
    )
    lines.append("")

    summary = funnel.get("summary", {})
    lines.append("## 漏斗")
    lines.append("")
    lines += _md_table(
        ["步骤", "数量"],
        [
            ["总数（原始输入行）", summary.get("total")],
            ["归一化后有效评论", summary.get("normalized_valid")],
            ["时间过滤后", summary.get("after_time_filter")],
            ["意愿通过（主池评论）", summary.get("after_intent_gate")],
            ["真人分过滤后", summary.get("after_real_filter")],
            ["去重后用户数", summary.get("after_dedupe_users")],
        ],
    )
    lines.append("")
    lines.append("> 计数口径：去重前按评论条数计，最后一行按用户数计。")
    lines.append("")

    lines.append("## 丢弃与备选池")
    lines.append("")
    lines += _md_table(
        ["环节", "原因", "条数"],
        [
            ["归一化", reason, count]
            for reason, count in funnel.get("normalization", {}).get("invalid_reasons", {}).items()
        ]
        + [
            ["时间过滤", reason, count]
            for reason, count in funnel.get("time_filter", {}).get("drop_reasons", {}).items()
        ]
        + [
            ["意愿闸门", reason, count]
            for reason, count in funnel.get("intent_gate", {}).get("drop_reasons", {}).items()
        ]
        + [
            ["意愿闸门（备选池）", reason, count]
            for reason, count in funnel.get("intent_gate", {}).get("backup_reasons", {}).items()
        ]
        + [
            ["真人分", reason, count]
            for reason, count in funnel.get("real_person", {}).get("drop_reasons", {}).items()
        ]
        + [
            ["去重", "same_user_lower_composite", funnel.get("dedupe", {}).get("collapsed", 0)]
        ],
    )
    lines.append("")
    lines.append(
        f"- 备选池：{funnel.get('backup_pool', {}).get('comments', 0)} 条评论，"
        f"{funnel.get('backup_pool', {}).get('unique_users', 0)} 个用户（不打分、不排名）。"
    )
    lines.append("")
    lines.append("## 分档")
    lines.append("")
    tiers = funnel.get("tiers", {})
    lines += _md_table(["档位", "用户数"], [["A", tiers.get("A", 0)], ["B", tiers.get("B", 0)], ["C", tiers.get("C", 0)]])
    lines.append("")

    lines.append(f"## 主清单 Top {top_n}")
    lines.append("")
    if main_rows:
        table_rows = []
        for row in main_rows[:top_n]:
            reason = str(row.get("reason") or "")
            if len(reason) > 100:
                reason = reason[:100] + "…"
            table_rows.append(
                [
                    row.get("tier"),
                    row.get("composite_score"),
                    row.get("user_id"),
                    row.get("nickname"),
                    row.get("intent_score"),
                    row.get("real_score"),
                    row.get("freshness"),
                    reason,
                ]
            )
        lines += _md_table(["档位", "综合分", "user_id", "昵称", "意愿分", "真人分", "新鲜度", "判定理由"], table_rows)
        if len(main_rows) > top_n:
            lines.append("")
            lines.append(f"仅展示前 {top_n} 个用户，完整清单见 `main_list.csv`。")
    else:
        lines.append("（无主清单用户）")
    lines.append("")

    lines.append("## 人工复核")
    lines.append("")
    lines.append("- A 档全部用户必须打开主页人工复核；`review_list.csv` 已包含 A 档全部用户。")
    lines.append("- 任何准备联系的用户也应加入人工复核；联系前确认是否真人、是否营销号、属地和画像是否属实、评论是否还在。")
    lines.append("- 画像为评论文字粗标结果，脚本输出不作为最终画像；请人工补全。")
    lines.append("")
    warnings = funnel.get("warnings", [])
    if warnings:
        lines.append("## 警告")
        lines.append("")
        for warning in warnings:
            lines.append(f"- {warning}")
        lines.append("")

    lines.append("## 权重回写")
    lines.append("")
    lines.append(
        "- 首批联系后记录各档位回复率（可用 `feedback` 命令读取 outreach log）；"
        "若高分档回复率没有明显高于低分档，调整权重或分档阈值后重跑，并保留两版 run 目录做对比。"
    )
    lines.append("")
    lines.append("## 附件")
    lines.append("")
    for name in [
        "main_list.csv",
        "main_list.jsonl",
        "backup_pool.csv",
        "backup_pool.jsonl",
        "review_list.csv",
        "funnel.json",
        "run_meta.json",
        "00_normalized.jsonl",
        "00_invalid_input.jsonl",
        "01_time_pass.jsonl",
        "01_time_drop.jsonl",
        "02_intent_main.jsonl",
        "02_intent_backup.jsonl",
        "02_intent_drop.jsonl",
        "03_real_pass.jsonl",
        "03_real_drop.jsonl",
        "04_users.jsonl",
        "04_dedupe_drop.jsonl",
    ]:
        lines.append(f"- `{name}`")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
