from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import DEFAULT_BRAND_PATH, load_env_file, stable_json_hash
from .outputs import MAIN_FIELDS, read_jsonl, write_csv, write_json, write_jsonl
from .pipeline import run_batches
from .rule_draft import RuleDraftJudge

APPROVED_STATUS_TOKENS = ("通过", "同意", "可联系", "可跟进", "可以联系", "值得联系")
REJECTED_STATUS_TOKENS = (
    "不通过",
    "不同意",
    "不联系",
    "不可联系",
    "拒绝",
    "放弃",
    "不合适",
    "无法联系",
    "暂不",
    "先不",
)

REQUIRED_BRAND_FIELDS = ("brand_name", "product", "target_customer", "offer", "cta")

DRAFT_CSV_FIELDS: list[tuple[str, str]] = [
    ("user_id", "user_id"),
    ("nickname", "昵称"),
    ("tier", "档位"),
    ("review_status", "复核状态"),
    ("source_url", "来源链接"),
    ("message", "消息"),
    ("reference_quote", "参考原文"),
    ("why", "推荐理由"),
    ("risk_flags", "风险提示"),
    ("approval_status", "审批状态"),
    ("send_status", "发送状态"),
    ("reply_status", "回复状态"),
    ("note", "备注"),
]

SEARCH_USER_DRAFT_CSV_FIELDS: list[tuple[str, str]] = DRAFT_CSV_FIELDS + [
    ("platform", "平台"),
    ("profile_url", "主页链接"),
    ("matched_keywords", "匹配关键词"),
]


def _norm(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).strip().lower()
    return "".join(ch for ch in text if ch not in {" ", "\t", "_", "-"})


def is_approved_review_status(value: Any) -> bool:
    status = str(value or "").strip()
    if not status:
        return False
    if any(token in status for token in REJECTED_STATUS_TOKENS):
        return False
    if status.lower() in {"approve", "approved", "yes", "y", "ok"}:
        return True
    return any(token in status for token in APPROVED_STATUS_TOKENS)


def load_brand_profile(path: Path | None = None) -> dict[str, Any]:
    path = Path(path) if path is not None else DEFAULT_BRAND_PATH
    if not path.exists():
        raise FileNotFoundError(f"找不到品牌资料文件：{path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"品牌资料不是合法 JSON：{path}：{exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("品牌资料必须是 JSON 对象")
    profile = dict(data)
    profile.setdefault("operator", "")
    profile.setdefault("proof", "")
    profile.setdefault("tone", "简短、平等、不推销")
    profile.setdefault("contact", "")
    profile.setdefault(
        "constraints",
        [
            "第一条消息里不主动放链接、二维码或联系方式",
            "不编造认识对方、共同朋友或合作经历",
            "不承诺无法保证的效果",
        ],
    )
    for field in REQUIRED_BRAND_FIELDS:
        value = str(profile.get(field) or "").strip()
        if not value or "请填写" in value:
            raise ValueError(
                f"品牌资料字段 `{field}` 未填写或仍是占位符；请先编辑 {path}，"
                "或使用 --brand 指向你的真实品牌资料。"
            )
        profile[field] = value
    if "请填写" in str(profile.get("proof") or ""):
        profile["proof"] = ""
    if "请填写" in str(profile.get("operator") or ""):
        profile["operator"] = ""
    if not isinstance(profile.get("constraints"), list):
        raise ValueError("品牌资料 constraints 必须是字符串数组")
    profile["constraints"] = [str(item) for item in profile["constraints"]]
    return profile


def brand_sha256(profile: dict[str, Any]) -> str:
    return stable_json_hash(profile)


def read_review_rows(run_dir: Path) -> tuple[list[dict[str, str]], list[str]]:
    path = run_dir / "review_list.csv"
    if not path.exists():
        raise FileNotFoundError(
            f"找不到人工复核清单：{path}。请先运行 screen，生成 review_list.csv。"
        )
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError("review_list.csv 没有表头或为空")
        fieldnames = list(reader.fieldnames)
        rows = [dict(row) for row in reader]
    for field in ("复核状态", "复核备注"):
        if field not in fieldnames:
            fieldnames.append(field)
    for row in rows:
        row.setdefault("复核状态", "")
        row.setdefault("复核备注", "")
    return rows, fieldnames


def apply_review_decisions(run_dir: Path, decisions_path: Path) -> dict[str, Any]:
    run_dir = Path(run_dir)
    review_rows, fieldnames = read_review_rows(run_dir)
    main_by_user = {
        str(row.get("user_id")): row for row in read_jsonl(run_dir / "main_list.jsonl")
    }
    text = Path(decisions_path).read_text(encoding="utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("复核决策 CSV 没有表头")
    normalized_headers = {_norm(name): name for name in reader.fieldnames}
    aliases = {
        "user_id": ("user_id", "userid", "uid", "用户id"),
        "status": ("复核状态", "review_status", "status", "状态"),
        "note": ("复核备注", "review_note", "note", "备注"),
    }
    columns: dict[str, str | None] = {}
    for target, names in aliases.items():
        columns[target] = next(
            (normalized_headers[_norm(alias)] for alias in names if _norm(alias) in normalized_headers),
            None,
        )
    if columns["user_id"] is None or columns["status"] is None:
        raise ValueError("复核决策 CSV 需要 user_id 和 复核状态 列")
    by_user = {str(row.get("user_id")): row for row in review_rows}
    updated = 0
    added = 0
    applied_at = datetime.now().astimezone().isoformat(timespec="seconds")
    audit_path = run_dir / "review_decisions_applied.jsonl"
    with audit_path.open("a", encoding="utf-8") as audit:
        for decision in reader:
            user_id = str(decision.get(columns["user_id"]) or "").strip()
            if not user_id:
                continue
            status = str(decision.get(columns["status"]) or "").strip()
            if not status:
                raise ValueError(f"user_id={user_id} 的复核状态为空")
            note = str(decision.get(columns["note"]) or "").strip() if columns["note"] else ""
            row = by_user.get(user_id)
            is_new = row is None
            if row is None:
                main_row = main_by_user.get(user_id)
                if main_row is None:
                    raise ValueError(f"user_id={user_id} 不在 review_list.csv 或 main_list.jsonl 中")
                row = {label: main_row.get(key) for key, label in MAIN_FIELDS}
                row["复核状态"] = status
                row["复核备注"] = note
                review_rows.append(row)
                by_user[user_id] = row
                added += 1
            else:
                row["复核状态"] = status
                row["复核备注"] = note
                updated += 1
            audit.write(
                json.dumps(
                    {
                        "applied_at": applied_at,
                        "user_id": user_id,
                        "review_status": status,
                        "review_note": note,
                        "added_to_review_list": is_new,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    write_csv(run_dir / "review_list.csv", review_rows, [(name, name) for name in fieldnames])
    counts = Counter(str(row.get("复核状态") or "") for row in review_rows)
    approved = sum(1 for row in review_rows if is_approved_review_status(row.get("复核状态")))
    return {
        "updated": updated,
        "added": added,
        "total_rows": len(review_rows),
        "approved": approved,
        "status_counts": dict(counts),
        "review_list": str(run_dir / "review_list.csv"),
    }


def _tier_rank(tier: str) -> int:
    return {"A": 0, "B": 1, "C": 2}.get(str(tier or ""), 9)


def select_approved_candidates(run_dir: Path) -> list[dict[str, Any]]:
    run_dir = Path(run_dir)
    review_rows, _ = read_review_rows(run_dir)
    main_by_user = {
        str(row.get("user_id")): row for row in read_jsonl(run_dir / "main_list.jsonl")
    }
    candidates: list[dict[str, Any]] = []
    for row in review_rows:
        if not is_approved_review_status(row.get("复核状态")):
            continue
        user_id = str(row.get("user_id") or "").strip()
        main = main_by_user.get(user_id)
        if main is None:
            raise ValueError(f"复核通过的 user_id={user_id} 不在 main_list.jsonl 中")
        candidates.append(
            {
                "user_id": user_id,
                "nickname": main.get("nickname"),
                "tier": main.get("tier") or row.get("档位") or "",
                "review_status": str(row.get("复核状态") or ""),
                "review_note": str(row.get("复核备注") or ""),
                "content": str(main.get("content") or ""),
                "pain_quote": str(main.get("pain_quote") or ""),
                "source_url": main.get("source_url"),
                "comment_id": main.get("comment_id"),
                "comment_date": main.get("comment_date"),
                "composite_score": main.get("composite_score"),
            }
        )
    candidates.sort(
        key=lambda row: (
            _tier_rank(str(row.get("tier") or "")),
            -float(row.get("composite_score") or 0),
            str(row.get("user_id")),
        )
    )
    return candidates


def draft_risk_flags(message: str) -> list[str]:
    flags: list[str] = []
    text = message or ""
    if re.search(r"https?://|www\.|t\.me/|wa\.me/", text, flags=re.IGNORECASE):
        flags.append("包含链接")
    if re.search(
        r"微信|vx|wx|v信|whatsapp|telegram|电话|手机号|邮箱|email|@[A-Za-z0-9_.-]+",
        text,
        flags=re.IGNORECASE,
    ):
        flags.append("包含联系方式")
    if re.search(r"我们?(?:之前|上次|已经|早就)?(?:认识|聊过|合作过|见过)|老朋友|熟人|朋友介绍", text):
        flags.append("可能暗示已有关系")
    if re.search(r"保证|百分百|一定能|包治|稳赚|必赚", text):
        flags.append("可能有过度承诺")
    if len(text.strip()) > 180:
        flags.append("偏长（超过 180 字）")
    return flags


def _draft_id(user_id: str) -> str:
    return "d" + hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:12]


def _md(value: Any) -> str:
    return str(value or "").replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def _write_queue_markdown(path: Path, rows: list[dict[str, Any]], meta: dict[str, Any]) -> None:
    lines: list[str] = ["# 人工确认队列（仅草稿，未发送）", ""]
    lines.append("以下都是草稿，本工具不会自动发私信；请逐条确认后再由人工发送。")
    lines.append("")
    lines.append(f"- 品牌：{_md(meta.get('brand_profile', {}).get('brand_name'))}")
    lines.append(f"- 模式：{_md(meta.get('mode'))}")
    lines.append(f"- 候选数：{len(rows)}")
    lines.append("")
    for row in rows:
        lines.append(
            f"## {_md(row.get('user_id'))} · {_md(row.get('nickname') or '（无昵称）')} · "
            f"{_md(row.get('tier'))} · {_md(row.get('review_status'))}"
        )
        lines.append("")
        if row.get("source_url"):
            lines.append(f"- 来源链接：{_md(row.get('source_url'))}")
        lines.append(f"- 风险提示：{_md(row.get('risk_flags') or '无')}")
        lines.append(f"- 审批状态：{_md(row.get('approval_status'))}")
        lines.append("")
        lines.append("**草稿消息**")
        lines.append("")
        for line in str(row.get("message") or "").splitlines() or [""]:
            lines.append("> " + line)
        lines.append("")
        lines.append(f"- 参考原文：{_md(row.get('reference_quote'))}")
        lines.append(f"- 推荐理由：{_md(row.get('why'))}")
        lines.append("")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _build_judge(
    brand_profile: dict[str, Any],
    mode: str,
    model: str | None,
    base_url: str | None,
    max_output_tokens: int | None,
    temperature: float | None,
    timeout: float | None,
    api_key: str | None = None,
) -> Any:
    if mode == "offline":
        return RuleDraftJudge(brand_profile)
    if mode != "llm":
        raise ValueError(f"不支持的草稿模式：{mode}")
    load_env_file()
    from .llm_judge import OpenAIDraftJudge

    return OpenAIDraftJudge(
        brand_profile,
        api_key=api_key,
        model=model,
        base_url=base_url,
        max_output_tokens=max_output_tokens,
        temperature=temperature,
        timeout=timeout,
    )


def generate_drafts(
    run_dir: Path,
    brand_path: Path | None = None,
    mode: str = "llm",
    batch_size: int = 10,
    resume: bool = False,
    overwrite: bool = False,
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    max_output_tokens: int | None = None,
    temperature: float | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    run_dir = Path(run_dir)
    if not run_dir.exists():
        raise FileNotFoundError(f"run 目录不存在：{run_dir}")
    brand_path = Path(brand_path) if brand_path is not None else DEFAULT_BRAND_PATH
    brand_profile = load_brand_profile(brand_path)
    output_paths = [
        run_dir / "outreach_drafts.csv",
        run_dir / "outreach_drafts.jsonl",
        run_dir / "outreach_queue.md",
        run_dir / "draft_meta.json",
    ]
    if not overwrite and any(path.exists() for path in output_paths):
        raise FileExistsError(
            f"已存在草稿输出（{output_paths[0]}）。为避免覆盖人工编辑，默认不重写；"
            "请换新的 run 目录，或确认后加 --overwrite。"
    )
    brand_snapshot = brand_profile
    brand_hash = brand_sha256(brand_snapshot)
    candidates = select_approved_candidates(run_dir)
    if not candidates:
        raise ValueError(
            "复核清单中没有状态为“通过/同意/可联系”的候选。请先人工复核 review_list.csv，"
            "或运行 review 命令应用复核决策。"
        )
    judge = _build_judge(
        brand_snapshot,
        mode,
        model,
        base_url,
        max_output_tokens,
        temperature,
        timeout,
        api_key=api_key,
    )
    judge_signature = str(getattr(judge, "signature", "unknown"))
    model_name = str(getattr(judge, "model", "") or ("offline" if mode == "offline" else "llm"))
    items: list[dict[str, Any]] = []
    candidate_by_draft_id: dict[str, dict[str, Any]] = {}
    for candidate in candidates:
        draft_id = _draft_id(candidate["user_id"])
        if draft_id in candidate_by_draft_id:
            raise RuntimeError(f"草稿 ID 发生碰撞：{draft_id}")
        candidate_by_draft_id[draft_id] = candidate
        items.append(
            {
                "draft_id": draft_id,
                "content": candidate["content"],
                "pain_quote": candidate["pain_quote"],
            }
        )
    results = run_batches("drafts", items, judge, "draft", run_dir, batch_size, resume)
    created_at = datetime.now().astimezone().isoformat(timespec="seconds")
    rows: list[dict[str, Any]] = []
    for result in results:
        candidate = candidate_by_draft_id[str(result["draft_id"])]
        message = str(result.get("message") or "")
        flags = draft_risk_flags(message)
        rows.append(
            {
                "user_id": candidate["user_id"],
                "nickname": candidate.get("nickname"),
                "tier": candidate.get("tier"),
                "review_status": candidate.get("review_status"),
                "source_url": candidate.get("source_url"),
                "message": message,
                "reference_quote": str(result.get("reference_quote") or ""),
                "why": str(result.get("why") or ""),
                "risk_flags": "；".join(flags),
                "risk_flags_list": flags,
                "approval_status": "待人工确认",
                "send_status": "未发送",
                "reply_status": "",
                "note": "",
                "draft_id": candidate_draft_id(candidate),
                "draft_mode": mode,
                "comment_id": candidate.get("comment_id"),
                "comment_date": candidate.get("comment_date"),
                "composite_score": candidate.get("composite_score"),
                "brand_sha256": brand_hash,
                "judge_signature": judge_signature,
                "created_at": created_at,
            }
        )
    rows.sort(
        key=lambda row: (
            _tier_rank(str(row.get("tier") or "")),
            -float(row.get("composite_score") or 0),
            str(row.get("user_id")),
        )
    )
    write_csv(run_dir / "outreach_drafts.csv", rows, DRAFT_CSV_FIELDS)
    write_jsonl(run_dir / "outreach_drafts.jsonl", rows)
    review_rows, _ = read_review_rows(run_dir)
    meta: dict[str, Any] = {
        "created_at": created_at,
        "run_dir": str(run_dir),
        "brand_path": str(brand_path),
        "brand_sha256": brand_hash,
        "brand_profile": brand_snapshot,
        "mode": mode,
        "model": model_name,
        "judge_signature": judge_signature,
        "batch_size": batch_size,
        "approved_count": len(rows),
        "review_status_counts": dict(
            Counter(str(row.get("复核状态") or "") for row in review_rows)
        ),
        "source_review_list": str(run_dir / "review_list.csv"),
        "source_main_list": str(run_dir / "main_list.jsonl"),
        "outputs": {name: str(run_dir / name) for name in (
            "outreach_drafts.csv",
            "outreach_drafts.jsonl",
            "outreach_queue.md",
            "draft_meta.json",
        )},
    }
    _write_queue_markdown(run_dir / "outreach_queue.md", rows, meta)
    write_json(run_dir / "draft_meta.json", meta)
    return {
        "run_dir": str(run_dir),
        "approved_count": len(rows),
        "drafts_csv": str(run_dir / "outreach_drafts.csv"),
        "queue_md": str(run_dir / "outreach_queue.md"),
        "meta": str(run_dir / "draft_meta.json"),
        "mode": mode,
    }


def load_search_users(users_path: Path) -> tuple[list[dict[str, Any]], Path]:
    """Load users.json produced by search_social_users (or a directory containing it)."""
    path = Path(users_path)
    if path.is_dir():
        path = path / "users.json"
    if not path.is_file():
        raise FileNotFoundError(f"搜索用户文件不存在：{path}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        raw = raw.get("users") or raw.get("data") or raw.get("items") or []
    if not isinstance(raw, list):
        raise ValueError("users.json 格式不正确：需要用户数组。")
    users = [item for item in raw if isinstance(item, dict)]
    return users, path


def build_search_user_candidates(users: list[dict[str, Any]], max_users: int = 20) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    for user in users:
        platform = str(user.get("platform") or "").strip() or "unknown"
        platform_label = str(user.get("platform_label") or platform)
        nickname = str(user.get("nickname") or "").strip() or "未命名用户"
        profile_url = str(user.get("profile_url") or "").strip()
        bio = str(user.get("bio") or "").strip()
        keywords = [str(item).strip() for item in (user.get("matched_keywords") or []) if str(item).strip()]
        reason = str(user.get("matched_reason") or "").strip()
        posts = [item for item in (user.get("sample_posts") or []) if isinstance(item, dict)]
        raw_id = str(user.get("user_id") or "").strip()
        user_id = f"{platform}:{raw_id or profile_url or nickname}"
        if user_id in seen:
            continue
        seen.add(user_id)
        parts = [f"平台：{platform_label}", f"昵称：{nickname}"]
        if bio:
            parts.append(f"简介：{bio}")
        if keywords:
            parts.append(f"匹配关键词：{'、'.join(keywords)}")
        for post in posts[:3]:
            title = str(post.get("title") or "").strip()
            summary = str(post.get("summary") or "").strip()
            if title or summary:
                parts.append(f"相关作品：{title}。{summary}".strip("。 "))
        if reason:
            parts.append(f"相关依据：{reason}")
        content = "\n".join(parts)
        quote_candidates: list[str] = []
        for post in posts:
            title = str(post.get("title") or "").strip()
            if title:
                quote_candidates.append(title)
        if bio:
            quote_candidates.append(bio[:100].strip())
        if reason:
            quote_candidates.append(reason[:100].strip())
        if keywords:
            quote_candidates.append("、".join(keywords))
        pain_quote = next((item for item in quote_candidates if item and item in content), content[:80])
        source_url = profile_url or next(
            (str(post.get("url") or "").strip() for post in posts if str(post.get("url") or "").strip()),
            "",
        )
        candidates.append(
            {
                "user_id": user_id,
                "nickname": nickname,
                "tier": "搜索用户",
                "review_status": "搜索用户（未人工复核）",
                "content": content,
                "pain_quote": pain_quote,
                "source_url": source_url,
                "platform": platform_label,
                "profile_url": profile_url,
                "matched_keywords": " / ".join(keywords),
            }
        )
        if len(candidates) >= max(1, min(50, int(max_users))):
            break
    return candidates


def generate_search_user_drafts(
    *,
    users_path: Path,
    out_dir: Path,
    brand_path: Path | None = None,
    mode: str = "llm",
    max_users: int = 20,
    batch_size: int = 10,
    overwrite: bool = False,
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    max_output_tokens: int | None = None,
    temperature: float | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    """Generate first-contact drafts from search_social_users output; never sends."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    brand_path = Path(brand_path) if brand_path is not None else DEFAULT_BRAND_PATH
    brand_profile = load_brand_profile(brand_path)
    output_paths = [
        out_dir / "outreach_drafts.csv",
        out_dir / "outreach_drafts.jsonl",
        out_dir / "outreach_queue.md",
        out_dir / "draft_meta.json",
    ]
    if not overwrite and any(path.exists() for path in output_paths):
        raise FileExistsError(
            f"已存在草稿输出（{output_paths[0]}）。为避免覆盖人工编辑，默认不重写；请换输出目录或确认后 overwrite。"
        )
    raw_users, source_path = load_search_users(users_path)
    candidates = build_search_user_candidates(raw_users, max_users=max_users)
    if not candidates:
        raise ValueError("用户文件里没有可用于生成草稿的公开用户。")
    brand_hash = brand_sha256(brand_profile)
    judge = _build_judge(
        brand_profile,
        mode,
        model,
        base_url,
        max_output_tokens,
        temperature,
        timeout,
        api_key=api_key,
    )
    judge_signature = str(getattr(judge, "signature", "unknown"))
    model_name = str(getattr(judge, "model", "") or ("offline" if mode == "offline" else "llm"))
    candidate_by_draft_id: dict[str, dict[str, Any]] = {}
    items: list[dict[str, Any]] = []
    for candidate in candidates:
        draft_id = _draft_id(candidate["user_id"])
        while draft_id in candidate_by_draft_id:
            draft_id = "d" + hashlib.sha256((draft_id + "x").encode("utf-8")).hexdigest()[:12]
        candidate_by_draft_id[draft_id] = candidate
        items.append(
            {
                "draft_id": draft_id,
                "content": candidate["content"],
                "pain_quote": candidate["pain_quote"],
                "source_kind": "public_profile",
                "platform": candidate["platform"],
                "matched_keywords": candidate["matched_keywords"],
            }
        )
    results = run_batches("drafts", items, judge, "draft", out_dir, batch_size, False)
    created_at = datetime.now().astimezone().isoformat(timespec="seconds")
    rows: list[dict[str, Any]] = []
    for result in results:
        candidate = candidate_by_draft_id[str(result["draft_id"])]
        message = str(result.get("message") or "")
        flags = draft_risk_flags(message)
        rows.append(
            {
                "user_id": candidate["user_id"],
                "nickname": candidate["nickname"],
                "tier": candidate["tier"],
                "review_status": candidate["review_status"],
                "source_url": candidate["source_url"],
                "message": message,
                "reference_quote": str(result.get("reference_quote") or ""),
                "why": str(result.get("why") or ""),
                "risk_flags": "；".join(flags),
                "risk_flags_list": flags,
                "approval_status": "待人工确认",
                "send_status": "未发送",
                "reply_status": "",
                "note": "搜索用户未经筛选复核；发送前请人工核对主页、公开资料与平台授权。",
                "draft_id": candidate_draft_id(candidate),
                "draft_mode": mode,
                "comment_id": "",
                "comment_date": "",
                "composite_score": None,
                "brand_sha256": brand_hash,
                "judge_signature": judge_signature,
                "created_at": created_at,
                "platform": candidate["platform"],
                "profile_url": candidate["profile_url"],
                "matched_keywords": candidate["matched_keywords"],
            }
        )
    write_csv(out_dir / "outreach_drafts.csv", rows, SEARCH_USER_DRAFT_CSV_FIELDS)
    write_jsonl(out_dir / "outreach_drafts.jsonl", rows)
    meta: dict[str, Any] = {
        "created_at": created_at,
        "source_type": "search_users",
        "source_users": str(source_path),
        "out_dir": str(out_dir),
        "brand_path": str(brand_path),
        "brand_sha256": brand_hash,
        "brand_profile": brand_profile,
        "mode": mode,
        "model": model_name,
        "judge_signature": judge_signature,
        "batch_size": batch_size,
        "generated_count": len(rows),
        "review_required": True,
        "note": "搜索用户草稿未经筛选复核；所有记录发送状态为未发送，需人工核对后手动发送。",
        "outputs": {name: str(out_dir / name) for name in (
            "outreach_drafts.csv",
            "outreach_drafts.jsonl",
            "outreach_queue.md",
            "draft_meta.json",
        )},
    }
    _write_queue_markdown(out_dir / "outreach_queue.md", rows, meta)
    write_json(out_dir / "draft_meta.json", meta)
    return {
        "out_dir": str(out_dir),
        "draft_count": len(rows),
        "drafts_csv": str(out_dir / "outreach_drafts.csv"),
        "drafts_jsonl": str(out_dir / "outreach_drafts.jsonl"),
        "queue_md": str(out_dir / "outreach_queue.md"),
        "meta": str(out_dir / "draft_meta.json"),
        "mode": mode,
        "source_users": str(source_path),
        "review_required": True,
    }


def candidate_draft_id(candidate: dict[str, Any]) -> str:
    return _draft_id(str(candidate["user_id"]))
