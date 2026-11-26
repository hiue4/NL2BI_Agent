# NL2BI Agent

自然语言问数 Agent：**模型只负责理解语言和选工具，业务边界由确定性代码收口**。

电商场景（商品当前在售价 + 订单），模型全程接触不到 SQL 与表结构；图表必须携带本轮真实查询的证据，校验不过就不渲染。

完整设计见 [DEV_SPEC.md](DEV_SPEC.md)。

## 快速开始

```bash
python -m pip install -e ".[dev]"
python -c "import shutil; shutil.copyfile('.env.example','.env')"
python -c "from db.seed import seed; seed('data/nl2bi.db', reset=True)"
python -m uvicorn app.main:app --port 8000
```

> 打开 `.env` 把 `LLM_API_KEY` 填成真实 Key（DeepSeek 控制台创建），重启 uvicorn 生效。
> 不填 Key 时：`/api/chat` 会返回 `E_UPSTREAM_FAILED`，但全量测试与评测照常跑（用 FakeModel）。

## 目录

| 路径 | 作用 |
|---|---|
| `app/tools/` | 4 个只读工具 + 注册表 + 入参 Schema |
| `app/query/` | 只读查询层与聚合白名单（SQL 只在这里拼） |
| `app/runtime/` | Tool Loop、SSE 事件、上下文窗口 |
| `app/contracts/` | 参数指纹、结果哈希、证据绑定 |
| `db/` | Schema（含 `v_current_price` 当前态视图）与造数 |
| `eval/` | 30 条 golden set + 10 条证据坏样本 + 执行器 |
| `web/` | React + Vite + TypeScript + ECharts 前端 |
| `tools/spec_lint.py` | 规格一致性校验 |

## 常用命令

```bash
python -m pytest -q
python -m pytest tests/unit -q
python -m pytest tests/integration -q
python -m pytest tests/spec -q
python eval/run.py --cases eval/cases --out eval/report.json
python eval/run.py --cases eval/cases/bad --out eval/report_bad.json --expect-reject
python tools/spec_lint.py DEV_SPEC.md
```

## 三个关键设计

1. **模型没有 SQL 能力**：只有 4 个白名单工具，租户从请求头注入、不进入工具参数。
2. **当前态只有一个来源**：`v_current_price` 视图按「大促价 > 日常价 > 生效更晚」取唯一一行，模型查不到历史版本。
3. **图表可追溯**：`ChartSpec.evidence` 必须带本轮 `call_id / query_fingerprint / result_hash`，前端校验失败就把该图降级为文本。

## 已知边界

- 不做趋势/同比（`E_RANGE_UNSUPPORTED`），订单时间窗最多 90 天。
- 不做跨域计算（如毛利 = 售价 − 成本）。
- 服务端无状态，多轮历史由浏览器 `localStorage` 维护。
