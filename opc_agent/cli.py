from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path

from .config import DEFAULT_WEIGHTS_PATH, load_env_file, load_rules, load_weights
from .feedback import compute_feedback, update_weights
from .llm_judge import OpenAIJudge
from .outreach import apply_review_decisions, generate_drafts
from .outputs import write_json
from .pipeline import run_screening
from .rule_judge import RuleJudge


def _default_run_dir() -> Path:
    base = Path("runs") / datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = base
    suffix = 1
    while candidate.exists():
        candidate = Path(str(base) + f"-{suffix}")
        suffix += 1
    return candidate


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="评论线索筛选工作流")
    sub = parser.add_subparsers(dest="command", required=True)

    screen = sub.add_parser("screen", help="运行评论筛选")
    screen.add_argument("--input", required=True, help="评论 CSV/TSV/JSON/JSONL 文件")
    screen.add_argument("--out", default=None, help="输出目录；默认 runs/<时间戳>")
    screen.add_argument("--today", default=None, help="筛选当天，YYYY-MM-DD；默认本机当天")
    screen.add_argument("--mode", choices=["llm", "offline"], default="llm", help="llm 调用 OpenAI；offline 使用规则基线")
    screen.add_argument("--batch-size", type=int, default=50)
    screen.add_argument("--rules", default=None)
    screen.add_argument("--weights", default=None)
    screen.add_argument("--platform", default=None, help="平台名（如 xiaohongshu）：未指定 --weights 时读取 config/weights_<platform>.json")
    screen.add_argument("--column-map", default=None, help="JSON 文件：{目标字段: 源列名}")
    screen.add_argument("--resume", action="store_true", help="复用同一输出目录中已落盘的批次")
    screen.add_argument("--model", default=None)
    screen.add_argument("--base-url", default=None)
    screen.add_argument("--max-output-tokens", type=int, default=None)
    screen.add_argument("--temperature", type=float, default=None)
    screen.add_argument("--timeout", type=float, default=None)
    screen.add_argument("--planned-user-ids", default=None, help="逗号分隔的 user_id，强制加入人工复核清单")

    review = sub.add_parser("review", help="把人工复核决策应用到 review_list.csv")
    review.add_argument("--run-dir", required=True)
    review.add_argument("--decisions", required=True, help="复核决策 CSV：user_id,复核状态,复核备注")

    draft = sub.add_parser("draft", help="为已人工复核通过的候选生成私信草稿（不会发送）")
    draft.add_argument("--run-dir", required=True)
    draft.add_argument("--brand", default=None, help="品牌资料 JSON；默认 config/brand.json")
    draft.add_argument("--mode", choices=["llm", "offline"], default="llm")
    draft.add_argument("--batch-size", type=int, default=10)
    draft.add_argument("--resume", action="store_true", help="复用已落盘的草稿批次")
    draft.add_argument("--overwrite", action="store_true", help="覆盖已有草稿输出（会覆盖人工编辑，慎用）")
    draft.add_argument("--model", default=None)
    draft.add_argument("--base-url", default=None)
    draft.add_argument("--max-output-tokens", type=int, default=None)
    draft.add_argument("--temperature", type=float, default=None)
    draft.add_argument("--timeout", type=float, default=None)

    web = sub.add_parser("web", help="启动网站（LangGraph 助理 + 网站界面）")
    web.add_argument("--host", default=os.getenv("WEB_HOST", "127.0.0.1"))
    web.add_argument("--port", type=int, default=int(os.getenv("WEB_PORT", "8787")))
    web.add_argument("--reload", action="store_true", help="开发模式自动重载")

    feedback = sub.add_parser("feedback", help="按档位统计首批联系回复率")
    feedback.add_argument("--run-dir", required=True)
    feedback.add_argument("--log", required=True, help="outreach log CSV")
    feedback.add_argument("--out", default=None)

    weights = sub.add_parser("weights", help="查看或更新权重")
    weights_sub = weights.add_subparsers(dest="weights_command", required=True)
    show = weights_sub.add_parser("show")
    show.add_argument("--weights-file", default=None)
    show.add_argument("--platform", default=None, help="按平台读取：xiaohongshu → config/weights_xiaohongshu.json")
    set_cmd = weights_sub.add_parser("set")
    set_cmd.add_argument("--intent", type=float, default=None)
    set_cmd.add_argument("--real", type=float, default=None)
    set_cmd.add_argument("--freshness", type=float, default=None)
    set_cmd.add_argument("--tier-a", type=float, default=None)
    set_cmd.add_argument("--tier-b", type=float, default=None)
    set_cmd.add_argument("--basis", required=True, help="调整依据与日期说明")
    set_cmd.add_argument("--weights-file", default=None)
    set_cmd.add_argument("--history-file", default=None)
    return parser


def _cmd_screen(args: argparse.Namespace) -> int:
    load_env_file()
    rules_path = Path(args.rules) if args.rules else None
    weights_path = Path(args.weights) if args.weights else None
    rules = load_rules(rules_path)
    if weights_path is None and getattr(args, "platform", None):
        weights = load_weights(platform=args.platform)
    else:
        weights = load_weights(weights_path)
    column_map = None
    if args.column_map:
        column_map = json.loads(Path(args.column_map).read_text(encoding="utf-8"))
    today = date.fromisoformat(args.today) if args.today else date.today()
    planned = {value.strip() for value in (args.planned_user_ids or "").split(",") if value.strip()}
    out_dir = Path(args.out) if args.out else _default_run_dir()

    if args.mode == "offline":
        judge = RuleJudge(rules)
    else:
        judge = OpenAIJudge(
            rules,
            model=args.model,
            base_url=args.base_url,
            max_output_tokens=args.max_output_tokens,
            timeout=args.timeout,
            temperature=args.temperature,
        )
    result = run_screening(
        input_path=Path(args.input),
        out_dir=out_dir,
        judge=judge,
        rules=rules,
        weights=weights,
        mode=args.mode,
        batch_size=args.batch_size,
        today=today,
        resume=args.resume,
        planned_user_ids=planned,
    )
    print(f"run_dir: {result['out_dir']}")
    print(f"main_users: {result['main_rows']}")
    print(f"backup_comments: {result['backup_comments']}")
    if result["warnings"]:
        print("warnings:")
        for warning in result["warnings"]:
            print(f"- {warning}")
    print(f"report: {Path(result['out_dir']) / 'report.md'}")
    return 0


def _cmd_feedback(args: argparse.Namespace) -> int:
    result = compute_feedback(Path(args.run_dir), Path(args.log), Path(args.out) if args.out else None)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _cmd_review(args: argparse.Namespace) -> int:
    result = apply_review_decisions(Path(args.run_dir), Path(args.decisions))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _cmd_draft(args: argparse.Namespace) -> int:
    load_env_file()
    result = generate_drafts(
        run_dir=Path(args.run_dir),
        brand_path=Path(args.brand) if args.brand else None,
        mode=args.mode,
        batch_size=args.batch_size,
        resume=args.resume,
        overwrite=args.overwrite,
        model=args.model,
        base_url=args.base_url,
        max_output_tokens=args.max_output_tokens,
        temperature=args.temperature,
        timeout=args.timeout,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("提醒：这里只生成草稿，没有发送任何私信。")
    return 0


def _cmd_web(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run(
        "opc_agent.webapp:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level="info",
    )
    return 0


def _cmd_weights(args: argparse.Namespace) -> int:
    weights_path = Path(args.weights_file) if getattr(args, "weights_file", None) else None
    if args.weights_command == "show":
        platform = getattr(args, "platform", None)
        print(json.dumps(load_weights(weights_path, platform=platform) if platform else load_weights(weights_path), ensure_ascii=False, indent=2))
        return 0
    history_path = Path(args.history_file) if getattr(args, "history_file", None) else None
    updated = update_weights(
        weights_path,
        history_path,
        intent=args.intent,
        real=args.real,
        freshness=args.freshness,
        tier_a=args.tier_a,
        tier_b=args.tier_b,
        basis=args.basis,
    )
    print(json.dumps(updated, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "screen":
            return _cmd_screen(args)
        if args.command == "feedback":
            return _cmd_feedback(args)
        if args.command == "review":
            return _cmd_review(args)
        if args.command == "draft":
            return _cmd_draft(args)
        if args.command == "web":
            return _cmd_web(args)
        if args.command == "weights":
            return _cmd_weights(args)
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    parser.error("未知命令")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
