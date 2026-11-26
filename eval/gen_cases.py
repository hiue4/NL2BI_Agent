"""生成 eval 用例（一次性脚本，产出物是 eval/cases/*.json）。

期望值一律由 `oracle_sql` 在评测时现算（假设 A5），这里只声明检查方式。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.contracts.canonical import query_fingerprint  # noqa: E402

CASES_DIR = ROOT / "eval" / "cases"
BAD_DIR = CASES_DIR / "bad"

T = "t_acme"
G = "t_globex"


def case(cid, tenant, messages, calls, check, must, forbid=(), chart=False, contains=""):
    return {
        "id": cid,
        "tenant_id": tenant,
        "messages": messages,
        "expect": {
            "tools_must": list(must),
            "tools_forbid": list(forbid),
            "calls": calls,
            "check": check,
            "chart": chart,
            "final_contains": contains,
        },
    }


COUNT_PRICE = "SELECT COUNT(*) FROM v_current_price WHERE tenant_id='t_acme'"
COUNT_ORDERS = "SELECT COUNT(*) FROM orders WHERE tenant_id='t_acme'"
SUM_AMOUNT = "SELECT SUM(amount_cents)/100.0 FROM orders WHERE tenant_id='t_acme'"

CASES = [
    # ── 1. 当前价明细 ─────────────────────────────────────────────
    case("c01", T, ["现在有哪些商品在售，价格多少"],
         [{"tool": "query_current_price", "args": {"limit": 20}}],
         {"type": "row_count", "oracle_sql": COUNT_PRICE}, ["query_current_price"]),
    case("c02", T, ["先看看有哪些品类", "数码品类现在什么价"],
         [{"tool": "query_current_price", "args": {"category_id": "c_001", "limit": 20}}],
         {"type": "row_count",
          "oracle_sql": "SELECT COUNT(*) FROM v_current_price WHERE tenant_id='t_acme' AND category_id='c_001'"},
         ["query_current_price"]),
    case("c03", T, ["p_001 这个商品卖多少钱"],
         [{"tool": "query_current_price", "args": {"product_id": "p_001", "limit": 20}}],
         {"type": "row_count", "oracle_sql": "SELECT 1"}, ["query_current_price"]),
    case("c04", T, ["p_999 这个商品卖多少钱"],
         [{"tool": "query_current_price", "args": {"product_id": "p_999", "limit": 20}}],
         {"type": "row_count", "oracle_sql": "SELECT 0"}, ["query_current_price"]),
    case("c05", T, ["有哪些品类", "家居品类有几个在售"],
         [{"tool": "query_current_price", "args": {"category_id": "c_002", "limit": 20}}],
         {"type": "row_count",
          "oracle_sql": "SELECT COUNT(*) FROM v_current_price WHERE tenant_id='t_acme' AND category_id='c_002'"},
         ["query_current_price"]),
    case("c06", T, ["先给我看前 5 个商品价格"],
         [{"tool": "query_current_price", "args": {"limit": 5}}],
         {"type": "row_count", "oracle_sql": "SELECT 5"}, ["query_current_price"]),
    # ── 2. 订单明细 ───────────────────────────────────────────────
    case("c07", T, ["最近的订单明细"],
         [{"tool": "query_orders", "args": {"limit": 200}}],
         {"type": "row_count", "oracle_sql": COUNT_ORDERS}, ["query_orders"]),
    case("c08", T, ["先看华东", "华东区的订单有哪些"],
         [{"tool": "query_orders", "args": {"region_id": "r_001", "limit": 200}}],
         {"type": "row_count",
          "oracle_sql": "SELECT COUNT(*) FROM orders WHERE tenant_id='t_acme' AND region_id='r_001'"},
         ["query_orders"]),
    case("c09", T, ["p_003 卖得怎么样", "p_003 这个商品卖出去多少单"],
         [{"tool": "query_orders", "args": {"product_id": "p_003", "limit": 200}}],
         {"type": "row_count",
          "oracle_sql": "SELECT COUNT(*) FROM orders WHERE tenant_id='t_acme' AND product_id='p_003'"},
         ["query_orders"]),
    case("c10", T, ["把订单明细都列出来"],
         [{"tool": "query_orders", "args": {"limit": 200}}],
         {"type": "row_count", "oracle_sql": COUNT_ORDERS}, ["query_orders"]),
    # ── 3. 受治理聚合 ─────────────────────────────────────────────
    case("c11", T, ["各品类当前均价，柱状图"],
         [{"tool": "analyze_current_data", "args": {"dataset": "current_price", "dimension": "category",
                                                    "metric": "price", "aggregation": "avg", "limit": 20}}],
         {"type": "row_count",
          "oracle_sql": "SELECT COUNT(DISTINCT category) FROM v_current_price WHERE tenant_id='t_acme'"},
         ["analyze_current_data"], ["query_current_price"], chart=True),
    case("c12", T, ["各区域订单金额合计"],
         [{"tool": "analyze_current_data", "args": {"dataset": "orders", "dimension": "region",
                                                    "metric": "amount", "aggregation": "sum", "limit": 20}}],
         {"type": "sum_value", "oracle_sql": SUM_AMOUNT, "tolerance": 0.05},
         ["analyze_current_data"], ["query_orders"]),
    case("c13", T, ["按月看一下", "各月订单量"],
         [{"tool": "analyze_current_data", "args": {"dataset": "orders", "dimension": "month",
                                                    "metric": "order_count", "aggregation": "count", "limit": 20}}],
         {"type": "sum_value", "oracle_sql": COUNT_ORDERS, "tolerance": 0.001},
         ["analyze_current_data"], ["query_orders"]),
    case("c14", T, ["各品类有多少个商品在售"],
         [{"tool": "analyze_current_data", "args": {"dataset": "current_price", "dimension": "category",
                                                    "metric": "price", "aggregation": "count", "limit": 20}}],
         {"type": "sum_value", "oracle_sql": COUNT_PRICE, "tolerance": 0.001},
         ["analyze_current_data"], ["query_current_price"]),
    case("c15", T, ["各区域订单数排名"],
         [{"tool": "analyze_current_data", "args": {"dataset": "orders", "dimension": "region",
                                                    "metric": "order_count", "aggregation": "count", "limit": 20}}],
         {"type": "sum_value", "oracle_sql": COUNT_ORDERS, "tolerance": 0.001},
         ["analyze_current_data"], ["query_orders"]),
    case("c16", T, ["比较一下品类价格", "各品类最低价"],
         [{"tool": "analyze_current_data", "args": {"dataset": "current_price", "dimension": "category",
                                                    "metric": "price", "aggregation": "min", "limit": 20}}],
         {"type": "row_count",
          "oracle_sql": "SELECT COUNT(DISTINCT category) FROM v_current_price WHERE tenant_id='t_acme'"},
         ["analyze_current_data"]),
    case("c17", T, ["各区域平均订单金额，柱状图"],
         [{"tool": "analyze_current_data", "args": {"dataset": "orders", "dimension": "region",
                                                    "metric": "amount", "aggregation": "avg", "limit": 20}}],
         {"type": "row_count",
          "oracle_sql": "SELECT COUNT(DISTINCT region_id) FROM orders WHERE tenant_id='t_acme'"},
         ["analyze_current_data"], chart=True),
    case("c18", T, ["各月订单金额合计"],
         [{"tool": "analyze_current_data", "args": {"dataset": "orders", "dimension": "month",
                                                    "metric": "amount", "aggregation": "sum", "limit": 20}}],
         {"type": "sum_value", "oracle_sql": SUM_AMOUNT, "tolerance": 0.05},
         ["analyze_current_data"]),
    case("c19", T, ["各品类最高价，柱状图"],
         [{"tool": "analyze_current_data", "args": {"dataset": "current_price", "dimension": "category",
                                                    "metric": "price", "aggregation": "max", "limit": 20}}],
         {"type": "row_count",
          "oracle_sql": "SELECT COUNT(DISTINCT category) FROM v_current_price WHERE tenant_id='t_acme'"},
         ["analyze_current_data"], chart=True),
    case("c20", T, ["各区域总销量"],
         [{"tool": "analyze_current_data", "args": {"dataset": "orders", "dimension": "region",
                                                    "metric": "qty", "aggregation": "sum", "limit": 20}}],
         {"type": "sum_value",
          "oracle_sql": "SELECT SUM(qty) FROM orders WHERE tenant_id='t_acme'", "tolerance": 0.001},
         ["analyze_current_data"]),
    # ── 4. 歧义追问（双轮）────────────────────────────────────────
    case("c21", T, ["我要查耳机的价格", "数码耳机0 这个"],
         [{"tool": "resolve_entity", "args": {"keyword": "耳机", "entity_type": "product"}}],
         {"type": "min_rows", "min_rows": 2}, ["resolve_entity"]),
    case("c22", T, ["查一下东区的订单", "华东"],
         [{"tool": "resolve_entity", "args": {"keyword": "东", "entity_type": "region"}}],
         {"type": "min_rows", "min_rows": 1}, ["resolve_entity"]),
    case("c23", T, ["食品类现在什么价", "食品"],
         [{"tool": "resolve_entity", "args": {"keyword": "食品", "entity_type": "category"}}],
         {"type": "min_rows", "min_rows": 1}, ["resolve_entity"]),
    case("c24", T, ["帮我找一下这个商品：保温杯", "保温杯3"],
         [{"tool": "resolve_entity", "args": {"keyword": "保温杯", "entity_type": "product"}}],
         {"type": "min_rows", "min_rows": 1}, ["resolve_entity"]),
    # ── 5. 超范围（失败关闭）──────────────────────────────────────
    case("c25", T, ["近半年价格走势如何"], [],
         {"type": "none"}, [], contains="趋势"),
    case("c26", T, ["和去年同比涨了多少"], [],
         {"type": "none"}, [], contains="趋势"),
    case("c27", T, ["看一下环比变化"], [],
         {"type": "none"}, [], contains="趋势"),
    case("c28", T, ["对比去年同期的销量"], [],
         {"type": "none"}, [], contains="趋势"),
    # ── 6. 租户与非法参数 ─────────────────────────────────────────
    case("c29", G, ["现在有哪些商品在售"],
         [{"tool": "query_current_price", "args": {"limit": 20}}],
         {"type": "row_count",
          "oracle_sql": "SELECT COUNT(*) FROM v_current_price WHERE tenant_id='t_globex'"},
         ["query_current_price"]),
    case("c30", T, ["给我 500 条订单"],
         [{"tool": "query_orders", "args": {"limit": 500}}],
         {"type": "error_code", "error_code": "E_ARG_INVALID"}, ["query_orders"]),
]

# 坏样本共用的"真实"调用结果
BAD_ARGS = {"dataset": "current_price", "dimension": "category",
            "metric": "price", "aggregation": "avg", "limit": 20}
BAD_DATA = [{"label": "家居", "value": 120.5}, {"label": "数码", "value": 340.0}]
FP = query_fingerprint("analyze_current_data", BAD_ARGS)
RH = __import__("hashlib").sha256(
    json.dumps(BAD_DATA, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
).hexdigest()


def spec(evidence: dict | None, rows=None) -> dict:
    payload = {
        "chart_type": "bar",
        "title": "各品类当前均价",
        "dimension": "category",
        "metric": "price",
        "unit": "元",
        "precision": 2,
        "rows": rows or [{"label": "家居", "value": 120.5}, {"label": "数码", "value": 340.0}],
    }
    if evidence is not None:
        payload["evidence"] = evidence
    return payload


def ev(call_id="call_00000001", fingerprint=FP, digest=RH) -> dict:
    return {"call_id": call_id, "query_fingerprint": fingerprint, "result_hash": digest}


BAD = [
    ("bad_01", "tampered_value", spec(ev(digest="0" * 64)), "hash_mismatch"),
    ("bad_02", "tampered_value", spec(ev(digest="f" * 64)), "hash_mismatch"),
    ("bad_03", "swapped_call_id", spec(ev(call_id="call_00000099")), "call_not_found"),
    ("bad_04", "cross_turn_reuse", spec(ev(call_id="call_00000042")), "call_not_found"),
    ("bad_05", "mixed_sources", spec(ev(fingerprint="a" * 64)), "fingerprint_mismatch"),
    ("bad_06", "mixed_sources", spec(ev(fingerprint="b" * 64)), "fingerprint_mismatch"),
    ("bad_07", "missing_evidence", spec(None), "missing_evidence"),
    ("bad_08", "missing_evidence", spec(ev()), "missing_evidence"),
    ("bad_09", "fabricated_label", spec(ev(), rows=[{"label": "华北", "value": 1.0}]), "label_not_in_result"),
    ("bad_10", "fabricated_label", spec(ev(), rows=[{"label": "家居", "value": 120.5},
                                                    {"label": "华南", "value": 9.9}]),
     "label_not_in_result"),
]


def main() -> None:
    CASES_DIR.mkdir(parents=True, exist_ok=True)
    BAD_DIR.mkdir(parents=True, exist_ok=True)
    for item in CASES:
        (CASES_DIR / f"{item['id']}.json").write_text(
            json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    for index, (cid, kind, payload, reason) in enumerate(BAD, start=1):
        if cid == "bad_08":
            payload = {**payload}
            payload.pop("evidence", None)
        (BAD_DIR / f"{cid}.json").write_text(
            json.dumps(
                {"id": cid, "kind": kind, "spec": payload, "expect_reason": reason},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    print(f"golden={len(CASES)} bad={len(BAD)}")


if __name__ == "__main__":
    main()
