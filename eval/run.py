"""离线评测执行器。

用法：
    python eval/run.py --cases eval/cases --out eval/report.json
    python eval/run.py --cases eval/cases/bad --expect-reject

fake 模式（默认，无需 API Key）用「回放模型」按用例声明的 calls 执行，
验证的是 工具 → oracle → 证据绑定 这条链路本身；`pass_rate` 不代表模型质量，
真实模型质量需要 `--model live`（依赖 LLM_API_KEY）。
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.contracts.canonical import query_fingerprint, result_hash  # noqa: E402
from app.contracts.evidence import verify_chart_spec  # noqa: E402
from app.llm.base import ChatModel, ModelReply, ToolCallRequest  # noqa: E402
from app.policy import decide  # noqa: E402
from app.prompts import SYSTEM_PROMPT  # noqa: E402
from app.runtime.context import build_context  # noqa: E402
from app.runtime.loop import run_turn  # noqa: E402
from app.tools.impl import ToolContext, run_tool  # noqa: E402
from app.tools.schemas import ChartSpec, ToolResult  # noqa: E402
from db.seed import seed  # noqa: E402


class ReplayModel:
    """回放模型：按用例声明的 calls 依次调用工具，最后用真实结果拼出图表。"""

    def __init__(self, calls: list[dict[str, Any]], want_chart: bool) -> None:
        self.calls = calls
        self.want_chart = want_chart
        self.index = 0

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ModelReply:
        if self.index < len(self.calls):
            call = self.calls[self.index]
            self.index += 1
            return ModelReply(
                tool_calls=[
                    ToolCallRequest(call_id=f"replay_{self.index}", name=call["tool"],
                                    arguments=call["args"])
                ]
            )

        text = "已根据查询结果整理。"
        chart_blocks = [m for m in messages if m.get("role") == "tool"]
        if self.want_chart and chart_blocks:
            payload = json.loads(chart_blocks[-1]["content"])
            rows = [{"label": row["label"], "value": row["value"]} for row in payload["data"]]
            chart = {
                "chart_type": "bar",
                "title": "查询结果",
                "dimension": "label",
                "metric": "value",
                "unit": "",
                "precision": 2,
                "rows": rows,
                "evidence": {
                    "call_id": payload["call_id"],
                    "query_fingerprint": payload["query_fingerprint"],
                    "result_hash": payload["result_hash"],
                },
            }
            text += "\n\n```chart\n" + json.dumps(chart, ensure_ascii=False) + "\n```"
        return ModelReply(content=text)


@dataclass
class CaseResult:
    case_id: str
    passed: bool
    failures: list[str] = field(default_factory=list)
    llm_calls: int = 0
    elapsed_ms: int = 0
    tool_names: list[str] = field(default_factory=list)


def _last_result(results: dict[str, ToolResult]) -> ToolResult | None:
    return list(results.values())[-1] if results else None


def _check(case: dict[str, Any], result: ToolResult | None, outcome) -> list[str]:
    spec = case["expect"]["check"]
    kind = spec["type"]
    failures: list[str] = []

    if kind == "none":
        return failures
    if result is None:
        return ["工具未返回结果，无法校验"]

    if kind == "row_count":
        expected = _scalar(spec["oracle_sql"])
        if len(result.data) != expected:
            failures.append(f"行数 {len(result.data)} != oracle {expected}")
    elif kind == "sum_value":
        expected = float(_scalar(spec["oracle_sql"]))
        actual = sum(float(row["value"]) for row in result.data)
        if abs(actual - expected) > float(spec.get("tolerance", 0.01)):
            failures.append(f"合计 {actual} != oracle {expected}")
    elif kind == "min_rows":
        if len(result.data) < int(spec["min_rows"]):
            failures.append(f"候选数 {len(result.data)} < {spec['min_rows']}")
    elif kind == "error_code":
        if result.error_code != spec["error_code"]:
            failures.append(f"错误码 {result.error_code} != {spec['error_code']}")
    return failures


def _scalar(sql: str) -> float:
    settings = get_settings()
    conn = sqlite3.connect(settings.db_path)
    try:
        row = conn.execute(sql).fetchone()
    finally:
        conn.close()
    return float(row[0])


def run_case(case: dict[str, Any], model: ChatModel) -> CaseResult:
    settings = get_settings()
    started = time.perf_counter()
    ctx = ToolContext(db_path=settings.db_path, tenant_id=case["tenant_id"])
    message = case["messages"][-1]
    messages = build_context(
        history=[{"role": "user", "content": text} for text in case["messages"]],
        window_turns=settings.history_window_turns,
        max_chars=settings.tool_result_max_chars,
        system_prompt=SYSTEM_PROMPT,
    )
    failures: list[str] = []
    try:
        turn = run_turn(
            model=model,
            ctx=ctx,
            decision=decide(message),
            messages=messages,
            emit=lambda event: None,
            max_llm_steps=settings.max_llm_steps,
        )
    except Exception as exc:  # 评测要记录失败而不是中断
        return CaseResult(case_id=case["id"], passed=False, failures=[f"异常: {exc}"])

    names = [result.tool for result in turn.tool_results.values()]
    expect = case["expect"]
    if not set(expect["tools_must"]).issubset(names):
        failures.append(f"缺少必需工具: {set(expect['tools_must']) - set(names)}")
    if set(expect["tools_forbid"]) & set(names):
        failures.append(f"出现了禁止工具: {set(expect['tools_forbid']) & set(names)}")
    if expect.get("chart") and not turn.charts:
        failures.append("未产出可信图表")
    if expect.get("final_contains") and expect["final_contains"] not in turn.content:
        failures.append(f"回答缺少关键词: {expect['final_contains']}")

    failures += _check(case, _last_result(turn.tool_results), expect["check"])

    return CaseResult(
        case_id=case["id"],
        passed=not failures,
        failures=failures,
        llm_calls=turn.llm_calls,
        elapsed_ms=int((time.perf_counter() - started) * 1000),
        tool_names=names,
    )


def summarize(results: list[CaseResult]) -> dict[str, Any]:
    total = len(results)
    passed = sum(1 for r in results if r.passed)
    latencies = sorted(r.elapsed_ms for r in results)
    p95 = latencies[min(len(latencies) - 1, int(round(0.95 * (len(latencies) - 1))))] if latencies else 0
    return {
        "total": total,
        "passed": passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "avg_llm_calls": round(sum(r.llm_calls for r in results) / total, 2) if total else 0.0,
        "p95_latency_ms": p95,
        "failures": {r.case_id: r.failures for r in results if not r.passed},
    }


def run_bad_cases(directory: Path) -> dict[str, Any]:
    settings = get_settings()
    base_result = ToolResult(
        call_id="call_00000001",
        tool="analyze_current_data",
        args_normalized={"dataset": "current_price", "dimension": "category",
                         "metric": "price", "aggregation": "avg", "limit": 20},
        query_fingerprint=query_fingerprint("analyze_current_data", {
            "dataset": "current_price", "dimension": "category",
            "metric": "price", "aggregation": "avg", "limit": 20,
        }),
        result_hash=result_hash([{"label": "家居", "value": 120.5},
                                 {"label": "数码", "value": 340.0}]),
        snapshot_version="",
        row_count=2,
        complete=True,
        data=[{"label": "家居", "value": 120.5}, {"label": "数码", "value": 340.0}],
    )
    rejected = 0
    details: dict[str, str] = {}
    for path in sorted(directory.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        spec = ChartSpec.model_validate(payload["spec"])
        outcome = verify_chart_spec(spec, {base_result.call_id: base_result})
        ok = (not outcome.ok) and outcome.reason == payload["expect_reason"]
        rejected += int(ok)
        details[payload["id"]] = "ok" if ok else f"got {outcome.reason}"
    return {"total": len(details), "rejected": rejected,
            "line": f"rejected {rejected}/{len(details)}", "details": details}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", default="eval/cases")
    parser.add_argument("--out", default="eval/report.json")
    parser.add_argument("--expect-reject", action="store_true")
    parser.add_argument("--model", choices=["fake", "live"], default="fake")
    args = parser.parse_args(argv)

    directory = Path(args.cases)
    settings = get_settings()
    seed(settings.db_path)

    if args.expect_reject:
        report = run_bad_cases(directory)
        print(report["line"])
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0 if report["rejected"] == report["total"] else 1

    cases = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("*.json"))]
    results: list[CaseResult] = []
    for case in cases:
        if args.model == "live":
            from app.llm.openai_compat import OpenAICompatModel

            model = OpenAICompatModel(
                base_url=settings.llm_base_url,
                api_key=settings.llm_api_key,
                model=settings.llm_model,
            )
        else:
            model = ReplayModel(case["expect"]["calls"], bool(case["expect"].get("chart")))
        results.append(run_case(case, model))

    summary = summarize(results)
    summary["mode"] = args.model
    summary["note"] = (
        "回放模式只验证 工具→oracle→证据 链路，pass_rate 不代表模型质量"
        if args.model == "fake"
        else "真实模型模式"
    )
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"pass {summary['passed']}/{summary['total']} rate={summary['pass_rate']} "
          f"llm_calls={summary['avg_llm_calls']} p95={summary['p95_latency_ms']}ms")
    if summary["failures"]:
        for case_id, failures in summary["failures"].items():
            print(f"  {case_id}: {failures}")
    return 0 if summary["passed"] == summary["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
