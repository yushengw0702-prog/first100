"""Run opc_agent's LLM screening through the local ww gateway (chat.completions).

背景：
  opc_agent.llm_judge.OpenAIJudge 使用 OpenAI Responses API 的
  responses.parse(instructions=..., text_format=PydanticModel)。
  本机的 ww 网关（http://localhost:7863/v1）的 /v1/responses 会忽略
  instructions，且不执行 text.format 的 JSON Schema 约束，导致解析失败。

本脚本只替换传输层：把 instructions + JSON Schema 一起放进 user 消息，
用 chat.completions + reasoning_effort="none" 调同一个 ww 模型；
原有 prompt、字段校验、quote 接地和漏斗业务逻辑全部沿用 opc_agent。
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any, get_args

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from openai import OpenAI  # noqa: E402

from opc_agent.config import load_rules, load_weights  # noqa: E402
from opc_agent.llm_judge import OpenAIJudge  # noqa: E402
from opc_agent.pipeline import run_screening  # noqa: E402

_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", flags=re.S)


def _prune_to_model(model_cls: type, data: Any) -> Any:
    """模型偶尔会多写字段（如 pain_quote_note）；按 Pydantic 模型字段裁剪掉。"""
    if not isinstance(data, dict):
        return data
    out = {key: value for key, value in data.items() if key in model_cls.model_fields}
    results_field = model_cls.model_fields.get("results")
    if results_field is not None and isinstance(out.get("results"), list):
        args = get_args(results_field.annotation)
        if args and isinstance(args[0], type):
            item_cls = args[0]
            out["results"] = [
                {key: value for key, value in item.items() if key in item_cls.model_fields}
                if isinstance(item, dict)
                else item
                for item in out["results"]
            ]
    return out


class ChatCompletionsAsResponses:
    """给 OpenAIJudge 用的最小适配器：暴露 responses.parse 一个方法。"""

    def __init__(self, client: OpenAI) -> None:
        self.client = client

    def parse(
        self,
        *,
        model: str,
        instructions: str,
        input: str,
        text_format: type,
        max_output_tokens: int | None = None,
        store: bool | None = None,
        temperature: float | None = None,
        **_: Any,
    ) -> SimpleNamespace:
        schema = json.dumps(text_format.model_json_schema(), ensure_ascii=False)
        prompt = (
            instructions
            + "\n\n请只输出一个合法 JSON 对象（不要 markdown 代码块，不要解释），"
            + "只包含以下 JSON Schema 定义的字段（不要添加任何额外字段）：\n"
            + schema
            + "\n\n"
            + input
        )
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "reasoning_effort": "none",
        }
        if max_output_tokens:
            kwargs["max_tokens"] = int(max_output_tokens)
        if temperature is not None:
            kwargs["temperature"] = temperature
        response = self.client.chat.completions.create(**kwargs)
        text = (response.choices[0].message.content or "").strip()
        match = _FENCE_RE.match(text)
        if match:
            text = match.group(1).strip()
        try:
            data = _prune_to_model(text_format, json.loads(text))
            parsed = text_format.model_validate(data)
        except Exception:
            parsed = None
        return SimpleNamespace(output_parsed=parsed, usage=response.usage)


def make_judge(rules: dict[str, Any], model: str, base_url: str, api_key: str) -> OpenAIJudge:
    # httpx 0.28.1 解析 "NO_PROXY=... ,[::1]" 会报 Invalid port；去掉方括号即可。
    for var in ("NO_PROXY", "no_proxy"):
        if var in os.environ and "[::1]" in os.environ[var]:
            os.environ[var] = os.environ[var].replace(",[::1]", "").replace("[::1]", "::1")
    client = OpenAI(api_key=api_key, base_url=base_url, timeout=120)
    return OpenAIJudge(
        rules,
        model=model,
        base_url=base_url,
        client=SimpleNamespace(responses=ChatCompletionsAsResponses(client)),
    )


def main() -> int:
    input_path = ROOT / "data" / "sample_comments.csv"
    out_dir = ROOT / "runs" / "run-20261219-llm"
    model = os.environ.get("OPENAI_MODEL", "global:deepseek-v4.1-flash")
    base_url = os.environ.get("OPENAI_BASE_URL", "http://localhost:7863/v1")
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        raise SystemExit("请先在环境变量里设置 OPENAI_API_KEY（本机 ww 网关的 api_key）")

    rules = load_rules()
    weights = load_weights()
    judge = make_judge(rules, model, base_url, api_key)
    result = run_screening(
        input_path=input_path,
        out_dir=out_dir,
        judge=judge,
        rules=rules,
        weights=weights,
        mode="llm",
        batch_size=50,
        today=date(2026, 12, 19),
    )
    print("run_dir:", result["out_dir"])
    print("main_users:", result["main_rows"])
    print("backup_comments:", result["backup_comments"])
    for w in result["warnings"]:
        print("warning:", w)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
