# eval 用例说明

## 目录

- `cases/c01..c30.json`：golden set（20 条单轮 + 10 条双轮）
- `cases/bad/bad_01..10.json`：证据注入坏样本
- `gen_cases.py`：用例生成脚本（一次性产出，改用例请改这里再重跑）
- `run.py`：评测执行器

## 用例结构

```json
{
  "id": "c11",
  "tenant_id": "t_acme",
  "messages": ["各品类当前均价，柱状图"],
  "expect": {
    "tools_must": ["analyze_current_data"],
    "tools_forbid": ["query_current_price"],
    "calls": [{"tool": "analyze_current_data", "args": {"...": "..."}}],
    "check": {"type": "row_count", "oracle_sql": "SELECT COUNT(DISTINCT category) FROM ..."},
    "chart": true,
    "final_contains": ""
  }
}
```

`calls` 是 fake 模式下的回放脚本（真实模型模式不使用）；`check.type` 取值：

| type | 含义 |
|---|---|
| `row_count` | 结果行数 == oracle 标量 |
| `sum_value` | 结果 value 之和 ≈ oracle 标量（容差见 `tolerance`） |
| `min_rows` | 结果行数 ≥ `min_rows`（歧义追问场景） |
| `error_code` | 工具返回该错误码（非法参数场景） |
| `none` | 不做数值校验（超范围拒绝场景，只验 `final_contains`） |

## 运行

```bash
python eval/run.py --cases eval/cases --out eval/report.json
python eval/run.py --cases eval/cases/bad --out eval/report_bad.json --expect-reject
```

## 口径

`--model fake`（默认）用回放模型执行用例声明的 `calls`，验证的是
**工具 → oracle → 证据绑定** 这条链路，`pass_rate` 不代表模型质量。
真实模型质量需要设置 `LLM_API_KEY` 后运行 `--model live`。
