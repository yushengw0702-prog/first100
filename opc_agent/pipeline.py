from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .config import file_sha256, stable_json_hash
from .normalize import normalize_input
from .outputs import (
    read_jsonl,
    write_backup_outputs,
    write_json,
    write_jsonl,
    write_main_outputs,
    write_report,
    write_review_outputs,
)
from .scoring import composite_score, tier_for
from .signals import build_real_score, compute_deterministic_signals
from .time_filter import run_time_filter

STAGE_ID_KEYS = {
    "intent": "comment_id",
    "real_signals": "comment_id",
    "profiles": "profile_id",
    "drafts": "draft_id",
}


def _validate_batch_results(items: list[dict[str, Any]], results: Any, id_key: str) -> list[dict[str, Any]]:
    if not isinstance(results, list):
        raise RuntimeError(f"判定结果不是列表：{type(results).__name__}")
    expected = [str(item[id_key]) for item in items]
    got = [str(result.get(id_key, "")) if isinstance(result, dict) else "" for result in results]
    if len(got) != len(expected) or len(set(got)) != len(got) or set(got) != set(expected):
        raise RuntimeError(
            f"{id_key} 不完整或不匹配：期望 {len(expected)} 条，得到 {len(got)} 条"
        )
    by_id = {str(result[id_key]): result for result in results}
    return [by_id[item_id] for item_id in expected]


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def run_batches(
    stage: str,
    items: list[dict[str, Any]],
    judge: Any,
    method_name: str,
    out_dir: Path,
    batch_size: int,
    resume: bool,
) -> list[dict[str, Any]]:
    if batch_size <= 0:
        raise ValueError("batch_size 必须大于 0")
    id_key = STAGE_ID_KEYS[stage]
    signature = str(getattr(judge, "signature", "unknown"))
    batch_dir = out_dir / "batches" / stage
    batch_dir.mkdir(parents=True, exist_ok=True)
    all_results: list[dict[str, Any]] = []
    total_batches = (len(items) + batch_size - 1) // batch_size
    for batch_index in range(total_batches):
        batch_items = items[batch_index * batch_size : (batch_index + 1) * batch_size]
        batch_key = stable_json_hash(batch_items)
        path = batch_dir / f"batch-{batch_index + 1:04d}.json"
        if resume and path.exists():
            batch = json.loads(path.read_text(encoding="utf-8"))
            if batch.get("judge_signature") != signature:
                raise RuntimeError(
                    f"{stage} 批次 {batch_index + 1} 的判定器签名与当前不一致；"
                    "请使用新的 run 目录，或先备份并删除对应批次后重跑。"
                )
            if batch.get("batch_key") != batch_key:
                raise RuntimeError(
                    f"{stage} 批次 {batch_index + 1} 的输入内容已变化；请使用新的 run 目录。"
                )
            results = _validate_batch_results(batch_items, batch.get("results"), id_key)
            print(
                f"[{stage}] batch {batch_index + 1}/{total_batches} reused ({len(batch_items)} items)",
                file=sys.stderr,
                flush=True,
            )
        else:
            method = getattr(judge, method_name)
            results = method(batch_items)
            results = _validate_batch_results(batch_items, results, id_key)
            usage = getattr(judge, "last_usage", None)
            _atomic_write_json(
                path,
                {
                    "stage": stage,
                    "batch_index": batch_index + 1,
                    "batch_key": batch_key,
                    "judge_signature": signature,
                    "item_ids": [str(item[id_key]) for item in batch_items],
                    "count": len(batch_items),
                    "results": results,
                    "usage": usage,
                    "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                },
            )
            print(
                f"[{stage}] batch {batch_index + 1}/{total_batches} done ({len(batch_items)} items)",
                file=sys.stderr,
                flush=True,
            )
        all_results.extend(results)
    return all_results


def _prepare_run_dir(
    out_dir: Path,
    input_path: Path,
    input_sha256: str,
    initial_meta: dict[str, Any],
    resume: bool,
) -> None:
    if out_dir.exists() and any(out_dir.iterdir()):
        if not resume:
            raise FileExistsError(
                f"输出目录已存在且非空：{out_dir}。请换新目录，或加 --resume 继续未完成/需要复用的运行。"
            )
        meta_path = out_dir / "run_meta.json"
        if meta_path.exists():
            previous = json.loads(meta_path.read_text(encoding="utf-8"))
            if previous.get("input_sha256") != input_sha256:
                raise RuntimeError(
                    "resume 时输入文件已变化（input_sha256 不一致）；请使用新的输出目录。"
                )
    else:
        out_dir.mkdir(parents=True, exist_ok=True)
    meta_path = out_dir / "run_meta.json"
    if not meta_path.exists():
        write_json(meta_path, initial_meta)


def _normalize_intent_result(result: dict[str, Any], content: str) -> dict[str, Any]:
    score = int(result.get("intent_score", 0))
    if score < 0 or score > 100:
        raise RuntimeError(f"intent_score 超出 0-100：{score}")
    pain_quote = str(result.get("pain_quote") or "")
    if pain_quote and pain_quote not in content:
        pain_quote = ""
    purchase_score = int(result.get("purchase_intent_score", 0) or 0)
    if purchase_score < 0 or purchase_score > 100:
        raise RuntimeError(f"purchase_intent_score 超出 0-100：{purchase_score}")
    purchase_quote = str(result.get("purchase_quote") or "")
    if purchase_quote and purchase_quote not in content:
        purchase_quote = ""
    if purchase_score >= 55 and not purchase_quote:
        # 无原文引用接地的购买分不可信，归零（与 LLM 判定器清洗口径一致）。
        purchase_score = 0
    has_pain = bool(result.get("has_specific_pain"))
    has_help = bool(result.get("has_help_ask"))
    return {
        "has_specific_pain": has_pain,
        "has_help_ask": has_help,
        "agree_only": bool(result.get("agree_only")),
        "intent_score": score,
        "pain_help_intent_score": score if (has_pain and has_help) else 0,
        "pain_quote": pain_quote,
        "purchase_intent_score": purchase_score,
        "purchase_quote": purchase_quote,
    }


def _run_intent_stage(
    records: list[dict[str, Any]],
    judge: Any,
    out_dir: Path,
    rules: dict[str, Any],
    batch_size: int,
    resume: bool,
) -> dict[str, Any]:
    main_min = int(rules["intent"]["main_min_score"])
    purchase_min = int(rules["intent"].get("purchase_min_score", 70))
    purchase_backup_min = int(rules["intent"].get("purchase_backup_min_score", 55))
    items = [{"comment_id": row["comment_id"], "content": row["content"]} for row in records]
    raw_results = (
        run_batches("intent", items, judge, "intent", out_dir, batch_size, resume) if items else []
    )
    by_id = {str(result["comment_id"]): result for result in raw_results}
    main_rows: list[dict[str, Any]] = []
    backup_rows: list[dict[str, Any]] = []
    drop_rows: list[dict[str, Any]] = []
    backup_reasons: Counter[str] = Counter()
    drop_reasons: Counter[str] = Counter()
    channels: Counter[str] = Counter()

    for record in records:
        result = _normalize_intent_result(by_id[str(record["comment_id"])], str(record["content"]))
        enriched = dict(record)
        enriched.update(result)
        enriched["intent_status"] = None
        pain_eff = int(result["pain_help_intent_score"])
        purchase = int(result["purchase_intent_score"])
        effective = max(pain_eff, purchase)
        enriched["intent_score"] = effective
        enriched["effective_intent_score"] = effective
        pain_main = pain_eff >= main_min
        purchase_main = purchase >= purchase_min
        if pain_main or purchase_main:
            channel = (
                "both"
                if (pain_main and purchase_main)
                else ("purchase_intent" if purchase_main else "pain_help")
            )
            enriched["intent_status"] = "main"
            enriched["intent_channel"] = channel
            channels[channel] += 1
            main_rows.append(enriched)
        elif pain_eff > 0:
            enriched["intent_status"] = "backup"
            enriched["intent_channel"] = "pain_help"
            enriched["backup_reason"] = f"intent_score_below_{main_min}"
            backup_reasons[enriched["backup_reason"]] += 1
            backup_rows.append(enriched)
        elif purchase >= purchase_backup_min:
            enriched["intent_status"] = "backup"
            enriched["intent_channel"] = "purchase_intent"
            enriched["backup_reason"] = f"purchase_intent_below_{purchase_min}"
            backup_reasons[enriched["backup_reason"]] += 1
            backup_rows.append(enriched)
        elif result["agree_only"]:
            enriched["intent_status"] = "backup"
            enriched["backup_reason"] = "agree_only"
            backup_reasons["agree_only"] += 1
            backup_rows.append(enriched)
        else:
            enriched["intent_status"] = "discard"
            enriched["drop_stage"] = "intent_gate"
            enriched["drop_reason"] = "no_specific_pain_and_help_ask"
            drop_reasons["no_specific_pain_and_help_ask"] += 1
            drop_rows.append(enriched)

    write_jsonl(out_dir / "02_intent_main.jsonl", main_rows)
    write_jsonl(out_dir / "02_intent_backup.jsonl", backup_rows)
    write_jsonl(out_dir / "02_intent_drop.jsonl", drop_rows)
    return {
        "input": len(records),
        "main": len(main_rows),
        "backup": len(backup_rows),
        "dropped": len(drop_rows),
        "drop_reasons": dict(drop_reasons),
        "backup_reasons": dict(backup_reasons),
        "channels": dict(channels),
        "main_rows": main_rows,
        "backup_rows": backup_rows,
    }


def _run_real_stage(
    main_rows: list[dict[str, Any]],
    judge: Any,
    out_dir: Path,
    rules: dict[str, Any],
    batch_size: int,
    resume: bool,
) -> dict[str, Any]:
    deterministic = compute_deterministic_signals(main_rows, rules)
    items = [{"comment_id": row["comment_id"], "content": row["content"]} for row in main_rows]
    raw_results = (
        run_batches("real_signals", items, judge, "real_signals", out_dir, batch_size, resume)
        if items
        else []
    )
    by_id = {str(result["comment_id"]): result for result in raw_results}
    pass_rows: list[dict[str, Any]] = []
    drop_rows: list[dict[str, Any]] = []
    drop_reasons: Counter[str] = Counter()
    real_min = int(rules["scoring"]["real_min"])

    for record in main_rows:
        comment_id = str(record["comment_id"])
        det = deterministic.get(comment_id, {})
        llm = by_id.get(comment_id, {})
        score_info = build_real_score(record, det, llm, rules)
        enriched = dict(record)
        enriched.update(
            {
                "real_score": score_info["real_score"],
                "real_signals": score_info["signals"],
                "real_applied": score_info["applied"],
                "reason": score_info["reason"],
                "deterministic_signals": det,
                "llm_signals": llm,
            }
        )
        if score_info["real_score"] < real_min:
            reason = f"real_score_below_{real_min}"
            enriched["drop_stage"] = "real_person"
            enriched["drop_reason"] = reason
            drop_reasons[reason] += 1
            drop_rows.append(enriched)
        else:
            pass_rows.append(enriched)

    write_jsonl(out_dir / "03_real_pass.jsonl", pass_rows)
    write_jsonl(out_dir / "03_real_drop.jsonl", drop_rows)
    return {
        "input": len(main_rows),
        "passed": len(pass_rows),
        "dropped": len(drop_rows),
        "drop_reasons": dict(drop_reasons),
        "pass_rows": pass_rows,
    }


def _dedupe_users(
    rows: list[dict[str, Any]],
    weights: dict[str, Any],
    out_dir: Path,
) -> tuple[list[dict[str, Any]], int]:
    by_user: dict[str, list[dict[str, Any]]] = defaultdict(list)
    scored_rows: list[dict[str, Any]] = []
    for row in rows:
        enriched = dict(row)
        enriched["composite_score"] = composite_score(
            int(enriched["intent_score"]),
            int(enriched["real_score"]),
            int(enriched["freshness"]),
            weights,
        )
        enriched["tier"] = tier_for(enriched["composite_score"], weights)
        scored_rows.append(enriched)
        by_user[str(enriched["user_id"])].append(enriched)

    chosen: list[dict[str, Any]] = []
    collapsed: list[dict[str, Any]] = []
    for user_id, user_rows in by_user.items():
        ordered = sorted(
            user_rows,
            key=lambda row: (
                -float(row["composite_score"]),
                int(row["days_ago"]),
                str(row["comment_id"]),
            ),
        )
        winner = ordered[0]
        chosen.append(winner)
        for loser in ordered[1:]:
            loser_copy = dict(loser)
            loser_copy["drop_stage"] = "dedupe"
            loser_copy["drop_reason"] = "same_user_lower_composite"
            loser_copy["chosen_comment_id"] = winner["comment_id"]
            collapsed.append(loser_copy)

    write_jsonl(out_dir / "04_dedupe_drop.jsonl", collapsed)
    return chosen, len(collapsed)


def run_screening(
    input_path: Path,
    out_dir: Path,
    judge: Any,
    rules: dict[str, Any],
    weights: dict[str, Any],
    mode: str,
    batch_size: int = 50,
    today: date | None = None,
    resume: bool = False,
    planned_user_ids: set[str] | None = None,
) -> dict[str, Any]:
    today = today or date.today()
    planned_user_ids = planned_user_ids or set()
    input_path = input_path.resolve()
    out_dir = out_dir.resolve()
    input_sha256 = file_sha256(input_path)
    judge_signature = str(getattr(judge, "signature", "unknown"))
    model = getattr(judge, "model", None)
    initial_meta: dict[str, Any] = {
        "input_path": str(input_path),
        "input_sha256": input_sha256,
        "today": today.isoformat(),
        "mode": mode,
        "judge_signature": judge_signature,
        "model": model,
        "batch_size": batch_size,
        "rules_version": rules.get("rule_version"),
        "weights_version": weights.get("version"),
        "weights_platform": weights.get("platform"),
        "weights_basis": weights.get("basis"),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    _prepare_run_dir(out_dir, input_path, input_sha256, initial_meta, resume)
    write_json(out_dir / "config_snapshot.json", {"rules": rules, "weights": weights})

    norm_stats = normalize_input(input_path, out_dir)
    time_stats = run_time_filter(
        out_dir / "00_normalized.jsonl",
        out_dir,
        rules,
        today=today,
        now=datetime.now().astimezone(),
    )
    time_pass = read_jsonl(out_dir / "01_time_pass.jsonl")

    intent_stats = _run_intent_stage(time_pass, judge, out_dir, rules, batch_size, resume)
    real_stats = _run_real_stage(intent_stats["main_rows"], judge, out_dir, rules, batch_size, resume)
    chosen, collapsed_count = _dedupe_users(real_stats["pass_rows"], weights, out_dir)

    profile_items = [
        {"profile_id": f"p{index:06d}", "content": str(row.get("content") or "")}
        for index, row in enumerate(chosen, start=1)
    ]
    profile_results = (
        run_batches("profiles", profile_items, judge, "profiles", out_dir, batch_size, resume)
        if profile_items
        else []
    )
    profile_by_id = {str(result["profile_id"]): result for result in profile_results}
    main_rows: list[dict[str, Any]] = []
    for index, row in enumerate(chosen, start=1):
        profile_id = f"p{index:06d}"
        profile = profile_by_id.get(profile_id, {})
        enriched = dict(row)
        enriched.update(
            {
                "gender": profile.get("gender", "未知") or "未知",
                "age_group": profile.get("age_group", "未知") or "未知",
                "occupation": profile.get("occupation", "未知") or "未知",
                "ip_location": enriched.get("ip_location") or "未知",
                "profile_evidence": {
                    "gender": profile.get("gender_quote", ""),
                    "age_group": profile.get("age_quote", ""),
                    "occupation": profile.get("occupation_quote", ""),
                },
            }
        )
        main_rows.append(enriched)

    main_rows.sort(
        key=lambda row: (
            -float(row["composite_score"]),
            int(row["days_ago"]),
            str(row["user_id"]),
        )
    )
    write_jsonl(out_dir / "04_users.jsonl", main_rows)

    backup_rows = intent_stats["backup_rows"]
    write_backup_outputs(out_dir, backup_rows)
    write_main_outputs(out_dir, main_rows)
    review_rows = [
        row
        for row in main_rows
        if row.get("tier") == "A" or str(row.get("user_id")) in planned_user_ids
    ]
    write_review_outputs(out_dir, review_rows)

    tiers = Counter(row["tier"] for row in main_rows)
    backup_unique_users = len({str(row.get("user_id")) for row in backup_rows})
    min_valid_users = int(rules["profile"]["min_valid_users_for_conclusion"])
    profile_tagged_users = sum(
        1
        for row in main_rows
        if any(row.get(field) not in {None, "", "未知"} for field in ("gender", "age_group", "occupation"))
    )
    warnings: list[str] = []
    if not main_rows:
        warnings.append("没有主清单用户；请检查输入数据、时间窗口和判定结果。")
    if len(main_rows) < min_valid_users:
        warnings.append(
            f"有效用户（去重后）仅 {len(main_rows)} 个，少于 {min_valid_users}；"
            "画像只能作为线索，不能用于下结论或做分组判断。"
        )
    if main_rows and profile_tagged_users < min_valid_users:
        warnings.append(
            f"带画像标签的用户仅 {profile_tagged_users} 个，少于 {min_valid_users}；画像统计不稳定。"
        )
    summary = {
        "total": norm_stats["total_input"],
        "normalized_valid": norm_stats["valid_input"],
        "after_time_filter": time_stats["passed"],
        "after_intent_gate": intent_stats["main"],
        "after_real_filter": real_stats["passed"],
        "after_dedupe_users": len(main_rows),
    }
    funnel: dict[str, Any] = {
        "summary": summary,
        "normalization": {
            "dropped": norm_stats["invalid_input"],
            "invalid_reasons": norm_stats["invalid_reasons"],
            "missing_nickname": norm_stats["missing_nickname"],
            "missing_time": norm_stats["missing_time"],
        },
        "time_filter": {
            "input": time_stats["input"],
            "passed": time_stats["passed"],
            "dropped": time_stats["dropped"],
            "drop_reasons": time_stats["drop_reasons"],
        },
        "intent_gate": {
            "input": intent_stats["input"],
            "main": intent_stats["main"],
            "backup": intent_stats["backup"],
            "dropped": intent_stats["dropped"],
            "drop_reasons": intent_stats["drop_reasons"],
            "backup_reasons": intent_stats["backup_reasons"],
        },
        "real_person": {
            "input": real_stats["input"],
            "passed": real_stats["passed"],
            "dropped": real_stats["dropped"],
            "drop_reasons": real_stats["drop_reasons"],
        },
        "dedupe": {
            "input": len(real_stats["pass_rows"]),
            "users": len(main_rows),
            "collapsed": collapsed_count,
        },
        "backup_pool": {
            "comments": len(backup_rows),
            "unique_users": backup_unique_users,
        },
        "tiers": {"A": tiers.get("A", 0), "B": tiers.get("B", 0), "C": tiers.get("C", 0)},
        "profile_tagged_users": profile_tagged_users,
        "warnings": warnings,
    }
    invariants = [
        ("normalization", norm_stats["total_input"], norm_stats["valid_input"] + norm_stats["invalid_input"]),
        ("time input", time_stats["input"], norm_stats["valid_input"]),
        ("time conservation", time_stats["passed"] + time_stats["dropped"], time_stats["input"]),
        ("intent input", intent_stats["input"], time_stats["passed"]),
        (
            "intent conservation",
            intent_stats["main"] + intent_stats["backup"] + intent_stats["dropped"],
            intent_stats["input"],
        ),
        ("real input", real_stats["input"], intent_stats["main"]),
        ("real conservation", real_stats["passed"] + real_stats["dropped"], real_stats["input"]),
        ("dedupe conservation", len(main_rows) + collapsed_count, real_stats["passed"]),
        ("tier conservation", sum(tiers.values()), len(main_rows)),
    ]
    for label, left, right in invariants:
        if left != right:
            raise RuntimeError(f"漏斗计数不守恒（{label}）：{left} != {right}")
    write_json(out_dir / "funnel.json", funnel)

    meta = dict(initial_meta)
    meta.update(
        {
            "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "model": model or judge_signature,
            "funnel_summary": summary,
            "warnings": warnings,
            "outputs": {
                "main_list": "main_list.csv",
                "backup_pool": "backup_pool.csv",
                "review_list": "review_list.csv",
                "funnel": "funnel.json",
                "report": "report.md",
            },
        }
    )
    write_json(out_dir / "run_meta.json", meta)
    write_report(out_dir / "report.md", meta, funnel, main_rows, backup_rows)
    return {
        "out_dir": str(out_dir),
        "main_rows": len(main_rows),
        "backup_comments": len(backup_rows),
        "warnings": warnings,
        "funnel": funnel,
    }
