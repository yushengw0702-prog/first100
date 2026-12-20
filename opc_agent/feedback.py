from __future__ import annotations

import csv
import json
import unicodedata
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .config import DEFAULT_WEIGHTS_HISTORY_PATH, DEFAULT_WEIGHTS_PATH, load_json, load_weights
from .outputs import write_json


def _norm(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).strip().lower()
    return "".join(ch for ch in text if ch not in {" ", "\t", "_", "-"})


def _truthy(value: Any) -> bool | None:
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y", "是", "已回复", "回复"}:
        return True
    if text in {"0", "false", "no", "n", "否", "未回复", "没回复", "未回"}:
        return False
    if text == "":
        return None
    return None


def read_tiers_from_run(run_dir: Path) -> dict[str, str]:
    path = run_dir / "main_list.jsonl"
    tiers: dict[str, str] = {}
    if not path.exists():
        return tiers
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            tiers[str(row.get("user_id"))] = str(row.get("tier") or "未知")
    return tiers


def read_outreach_log(log_path: Path) -> list[dict[str, Any]]:
    text = log_path.read_text(encoding="utf-8-sig")
    reader = csv.DictReader(text.splitlines())
    if not reader.fieldnames:
        raise ValueError("outreach log 没有表头")
    aliases = {
        "user_id": {"userid", "用户id", "uid"},
        "tier": {"tier", "档位"},
        "replied": {"replied", "reply", "是否回复", "回复", "回复状态"},
        "sent_at": {"sentat", "发送时间", "时间"},
        "note": {"note", "备注"},
    }
    norm_map = {_norm(name): name for name in reader.fieldnames}
    column: dict[str, str | None] = {}
    for field, names in aliases.items():
        column[field] = next((norm_map[_norm(alias)] for alias in names if _norm(alias) in norm_map), None)
    if column["user_id"] is None or column["replied"] is None:
        raise ValueError(f"outreach log 需要 user_id 和 replied 列；实际表头：{reader.fieldnames}")
    rows: list[dict[str, Any]] = []
    for row in reader:
        replied = _truthy(row.get(column["replied"]))
        if replied is None:
            continue
        rows.append(
            {
                "user_id": str(row.get(column["user_id"]) or "").strip(),
                "tier": str(row.get(column["tier"]) or "").strip() if column["tier"] else "",
                "replied": replied,
                "sent_at": str(row.get(column["sent_at"]) or "").strip() if column["sent_at"] else "",
                "note": str(row.get(column["note"]) or "").strip() if column["note"] else "",
            }
        )
    return rows


def compute_feedback(
    run_dir: Path,
    log_path: Path,
    out_path: Path | None = None,
) -> dict[str, Any]:
    tiers = read_tiers_from_run(run_dir)
    rows = read_outreach_log(log_path)
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unknown_tier = 0
    for row in rows:
        tier = row["tier"] or tiers.get(row["user_id"], "")
        if tier not in {"A", "B", "C"}:
            tier = "未知"
            unknown_tier += 1
        groups[tier].append(row)

    stats: dict[str, Any] = {}
    for tier in ("A", "B", "C", "未知"):
        group = groups.get(tier, [])
        sent = len(group)
        replied = sum(1 for row in group if row["replied"])
        stats[tier] = {
            "sent": sent,
            "replied": replied,
            "reply_rate": round(replied / sent, 4) if sent else None,
            "small_sample": sent < 5,
        }

    warnings: list[str] = []
    if stats["A"]["sent"] == 0:
        warnings.append("A 档尚无发送记录，无法评估高分档回复率。")
    for tier in ("A", "B", "C"):
        if stats[tier]["sent"] == 0:
            continue
        if stats[tier]["sent"] < 5:
            warnings.append(f"{tier} 档发送样本只有 {stats[tier]['sent']} 条，回复率波动大，暂不宜据此调整权重。")
    if stats["A"]["sent"] and stats["B"]["sent"] and stats["A"]["reply_rate"] <= stats["B"]["reply_rate"]:
        warnings.append("A 档回复率不高于 B 档：权重或分档阈值可能存在问题。")
    if stats["A"]["sent"] and stats["C"]["sent"] and stats["A"]["reply_rate"] <= stats["C"]["reply_rate"]:
        warnings.append("A 档回复率不高于 C 档：权重或分档阈值可能存在问题。")
    if unknown_tier:
        warnings.append(f"有 {unknown_tier} 条记录无法映射到 A/B/C 档，已归为“未知”。")

    meta_path = run_dir / "run_meta.json"
    meta: dict[str, Any] = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    result = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_dir": str(run_dir),
        "log_path": str(log_path),
        "weights_version": meta.get("weights_version"),
        "tiers": stats,
        "warnings": warnings,
        "note": "回复率是小样本观测；调整权重前请结合样本量与首批联系质量判断。",
    }
    write_json(out_path or (run_dir / "feedback_report.json"), result)
    return result


def update_weights(
    weights_path: Path | None = None,
    history_path: Path | None = None,
    *,
    intent: float | None = None,
    real: float | None = None,
    freshness: float | None = None,
    tier_a: float | None = None,
    tier_b: float | None = None,
    basis: str = "",
) -> dict[str, Any]:
    weights_path = weights_path or DEFAULT_WEIGHTS_PATH
    history_path = history_path or DEFAULT_WEIGHTS_HISTORY_PATH
    if not basis.strip():
        raise ValueError("调整权重必须提供 --basis（调整依据）")
    current = load_weights(weights_path)
    new_weights = dict(current["weights"])
    for key, value in (("intent", intent), ("real", real), ("freshness", freshness)):
        if value is not None:
            new_weights[key] = float(value)
    total = sum(new_weights.values())
    if abs(total - 1.0) > 1e-6:
        raise ValueError(f"权重之和必须为 1，当前为 {total:.6f}")
    new_tiers = dict(current["tiers"])
    if tier_a is not None:
        new_tiers["A"] = float(tier_a)
    if tier_b is not None:
        new_tiers["B"] = float(tier_b)
    if new_tiers["A"] < new_tiers["B"]:
        raise ValueError("分档阈值必须满足 A >= B")
    new_doc = {
        "version": int(current.get("version", 1)) + 1,
        "updated_at": date.today().isoformat(),
        "basis": basis.strip(),
        "weights": new_weights,
        "tiers": new_tiers,
    }
    write_json(weights_path, new_doc)
    with history_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(new_doc, ensure_ascii=False) + "\n")
    return new_doc
