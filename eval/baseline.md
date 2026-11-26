# 评测基线（T23）

> 口径：`--model fake`（回放模型），测试的是 **工具 → oracle → 证据绑定** 这条链路，
> `pass_rate` 不代表模型质量。真实模型基线需设置 `LLM_API_KEY` 后运行 `--model live`。
>
> 命令：`python eval/run.py --cases eval/cases --out eval/report.json`

| 轮次 | 改动 | pass | avg_llm_calls | p95_latency_ms |
|---|---|---|---|---|
| R1 | 初版 30 条用例 | 29/30（c07 的 oracle 未跟随调用参数） | 1.73 | 3 |
| R2 | 修正 c07 的 oracle（改为与调用一致的全量计数） | 30/30 | 1.73 | 3 |
| R3 | 补充 6 条双轮用例（单轮 20 / 双轮 10） | 30/30 | 1.73 | 3 |

坏样本（`--expect-reject`）：10/10 全部拦截，reason 与 `expect_reason` 一致。

## 说明

- `p95_latency_ms` 在回放模式下只有毫秒级，因为不调用真实模型；接真实模型后此列才有意义。
- 通过率已到 30/30，继续提升的空间不在用例而在模型选择与提示词，需要在 `--model live` 下重测。
