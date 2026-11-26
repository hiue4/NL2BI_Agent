# DEV_SPEC — NL2BI 智能问数 Agent

## 1. 文档状态与版本

| 项 | 值 |
|---|---|
| 文档状态 | **生效**（M0–M4 已交付；27 条验收命令全部实跑，见第 14 章） |
| 版本 | v0.3 |
| 日期 | 2026-11-25 |
| 适用阶段 | M0 – M4（见第 8 章） |
| 代码库现状 | **已实现**（后端 + 前端 + 评测，97 条自动化测试通过；`eval/report.json` 与 `eval/baseline.md` 为实测产物） |
| 权威性 | 本文件是唯一实现依据；与规划稿冲突时以本文件为准 |

> 状态说明：按规则 10，本文件已由「草案」升为「生效」——W01 已把 27 条验收命令全部实跑一遍，结果逐卡回填为 `实测` 行（第 8、9 章）。后续任何实现改动都必须同步本文件并记入第 13 章。

---

## 2. 项目概述与目标

### 2.1 背景与业务场景

**业务场景**：电商平台的商品价格与订单数据查询。

平台同时维护多个价格版本：日常价、大促价、调价后的新价，每个版本带审批状态（草稿 / 已审批 / 已撤销）和生效区间。运营同学想知道"华东各品类当前在售均价是多少""某商品本月卖了多少"，过去要提需求给数据同学排队写 SQL，一次问答以天计；而口头问"均价"时，双方对"当前"指哪个价格版本、对哪个字段取平均，往往要来回确认两轮。

这类问题的共同点是：**答案取决于"哪个版本当前有效"**——草稿价、已过期的大促价、下个月才生效的调价，都不能算进"当前在售"。而通用大模型直接写 SQL 时，查错版本不会报错，只会给一个看起来完全正确的数字。

**约束**：企业不能把数据库凭证和任意查询能力交给模型。租户可见性、"当前有效"的版本语义、聚合口径必须在服务端确定。

本项目交付一个**受治理的 NL2BI Agent**：模型只负责语言理解与工具选择，业务边界由确定性代码收口。

### 2.2 目标（可度量）

| 编号 | 目标 | 度量方式 |
|---|---|---|
| G1 | 模型全程无法执行任意 SQL | 工具注册表中不存在 SQL/表名类参数（`tests/unit/test_schemas.py`） |
| G2 | 图表中的每个数值可追溯到本轮某次真实工具调用 | 证据绑定校验拦截率 = 10/10（T22） |
| G3 | 简单问句端到端可用 | `POST /api/chat` 返回 SSE 并最终产出 1 条 `final` 事件（T16） |
| G4 | 效果可回归 | 有 API Key：30 条 golden set `pass@1 ≥ 0.80`；无 Key：30 条用例全部可执行且 oracle/证据断言通过，报告标注 `mode=fake`（T21） |
| G5 | 越权与超范围请求失败关闭 | `E_TENANT_FORBIDDEN` / `E_RANGE_UNSUPPORTED` 有可区分错误码（T03） |

### 2.3 非目标

- 不做跨域工作流（如"毛利率 = 当前售价 − 采购成本"，需要成本域参与）。
- 不做多智能体编排、不做微调、不做 RAG 知识库。
- 不做趋势 / 同比 / 环比分析（`E_RANGE_UNSUPPORTED`）；跨度 ≤ 90 天的时间窗明细查询保留。
- 不做生产级多租户治理后台（无租户管理界面、无审批流）。
- 不做写操作：改价、发起大促、订单退款一概不支持，全部工具只读。

### 2.4 成功标准

在本地 `python -m uvicorn app.main:app` 启动后，用浏览器完成"问一句 → 看到文字 + 1 张柱状图 → 图中数字与数据库查询一致"的闭环，且 `python -m pytest -q` 全绿。

---

## 3. 本阶段范围

- ✅ 做：
  - 单域只读查询：商品当前在售价、订单明细；
  - 受治理聚合：白名单 `dataset/dimension/metric/aggregation` 组合；
  - 4 个只读工具 + 严格参数校验 + 统一错误码；
  - 手写 Tool Loop（不引入 LangChain/LangGraph/任何 Agent 框架）；
  - SSE 流式输出 + 前端聊天页 + ECharts 渲染 + 证据绑定降级；
  - 30 条 golden set 离线评测 + 10 条证据注入坏样本。
- ❌ 不做（留到后续阶段）：
  - MCP 独立 Tool Server（当前工具与主进程同进程注册）；
  - 多轮持久化到服务端数据库（浏览器 localStorage 即可）；
  - Compaction/Checkpoint 长上下文压缩（只做滑动窗口 + 工具结果裁剪）；
  - 到岸成本等跨域链路；
  - LLM Judge、OpenTelemetry 追踪、Provider 主备切换。
- 🚫 明确禁止：
  - 不得引入 LangChain / LlamaIndex / AutoGen 等 Agent 编排框架；
  - 不得让任何工具接受 `sql`、`table_name`、`tenant_id` 作为模型可填参数；
  - 不得修改 `price_versions` 的既有列语义（新增列需走 C7 与迁移）；
  - 不得在前端直接渲染模型输出的 ECharts `option`（只接受 `ChartSpec`）。

---

## 4. 技术选型与理由

| 层 | 选择 | 版本 | 理由 | 被否方案 |
|---|---|---|---|---|
| 语言 | Python | 3.14.5（本机） | 本机唯一解释器；Pydantic 生态成熟 | TypeScript（需额外 Node 工具链） |
| Web | FastAPI + uvicorn | 0.155.0 / 0.53.0 | 原生支持 `StreamingResponse` 做 SSE；与 Pydantic 校验同源 | Flask（无内建 async 流式） |
| 校验 | Pydantic | 2.13.4 | 枚举 + 边界 + 模型校验一体化；错误信息可区分 | 手写 if/else（错误码难以统一） |
| 存储 | SQLite | 标准库 | 单文件、可 `git` 外复制、支持 VIEW；本阶段并发极低 | PostgreSQL（需额外服务与部署） |
| 存储访问 | `sqlite3` + 参数化 SQL | 标准库 | 无 ORM，SQL 完全受控（符合"模型不碰 SQL"的设计） | SQLAlchemy（抽象层掩盖 SQL 白名单） |
| 模型 | DeepSeek `deepseek-chat`（OpenAI 兼容） | 见第 10 章 | 支持 Function Calling，价格低 | GPT-4o（成本高）、本地模型（效果不稳） |
| HTTP 客户端 | httpx | 0.28.1 | 同时用于 SSE 集成测试 | requests（无 async） |
| 前端 | React + Vite + TypeScript | 见第 10 章 | 与 ECharts 生态契合 | Next.js（本阶段无 SSR 需求，增加复杂度） |
| 图表 | ECharts | 5.6.x | 中文标签/响应式成熟 | Chart.js（ECharts 更符合国内业务审美） |
| 测试 | pytest | 9.1.1 | 与 FastAPI `TestClient` 兼容 | unittest（样板代码多） |

---

## 5. 共享契约

> 以下每条都是「A 与 B 必须一致，否则静默失效」的规则。任务卡中的实现必须服从契约，**契约优先于任务**。

### 契约：C1 参数规范化与查询指纹

- **涉及模块**：`app/contracts/canonical.py` 与 `app/tools/impl.py` / `app/contracts/evidence.py` 必须保持一致
- **规则**：
  1. 规范化顺序：先按字段白名单剔除未声明字段 → 剔值为 `None` 的字段 → 字符串 `strip()` 并做 Unicode NFC → 枚举值转小写 → 金额转整数分。
  2. 序列化固定为 `json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))`。
  3. `query_fingerprint = sha256(f"{tool_name}\n{canonical_json(normalized_args)}").hexdigest()`，输出 64 位小写 hex。
  4. 指纹只由「工具名 + 规范化参数」决定，与调用时间、call_id、模型无关。
- **违反后果**：静默失效 —— 指纹不一致会导致合法图表被判为"证据绑定失败"并降级，用户看到"图表不可信"但系统无报错。
- **守护测试**：`tests/unit/test_canonical.py::test_fingerprint_stable_across_key_order`
- **变更要求**：修改任一规范化步骤必须同时改 `canonical.py` 与 `evidence.py`，并重跑 `eval/` 全量用例（历史指纹全部失效）。

### 契约：C2 结果哈希

- **涉及模块**：`app/contracts/canonical.py` 与 `app/contracts/evidence.py`
- **规则**：
  1. `result_hash = sha256(canonical_json(rows)).hexdigest()`，`rows` 为工具返回的 `data` 列表（已按稳定排序键排序）。
  2. 排序键：聚合结果按 `(dimension_value,)` 升序；明细按主键升序。空列表的哈希也必须稳定，不得返回 `None`。
- **违反后果**：静默失效 —— 同一份数据两次查询得到不同哈希，图表随机降级。
- **守护测试**：`tests/unit/test_canonical.py::test_result_hash_order_insensitive`
- **变更要求**：改变排序键即改变全部历史哈希，`eval/baseline.md` 必须重新生成。

### 契约：C3 金额精度与单位

- **涉及模块**：`db/schema.sql`（存储）与 `app/query/sqlite.py`、前端 `ChartBlock.tsx`（展示）
- **规则**：
  1. 所有金额在库内与工具返回中都是**整数「分」**，字段名以 `_cents` 结尾。
  2. 对外展示统一用 `Decimal(cents) / 100`，保留 2 位小数，`ROUND_HALF_UP`。
  3. 禁止用 float 参与金额计算或累加。
- **违反后果**：静默失效 —— `0.1 + 0.2` 类误差会让图表数值与数据库对不上，且只在部分数值上出现。
- **守护测试**：`tests/unit/test_canonical.py::test_money_format_round_half_up`
- **变更要求**：改单位必须同时改 DDL、查询层、前端格式化函数与全部用例期望值。

### 契约：C4 时间、时区、快照与当前价优先级

- **涉及模块**：`db/schema.sql`（`v_current_price`）、`app/query/sqlite.py`、`db/seed.py`
- **规则**：
  1. 所有时间字段为 UTC ISO8601 字符串，固定格式 `YYYY-MM-DDTHH:MM:SSZ`（无毫秒、无偏移）。
  2. 同一商品存在多个生效版本时，优先级固定为 **大促价 `promo` > 日常价 `regular` > `effective_from` 更晚者**；`v_current_price` 每个商品最多返回 1 行。
  3. 该优先级只在视图内实现，工具与模型都不参与判定；模型看到的就是"已经定好的一行当前价"。
  4. `db/seed.py` 必须保证同一商品、同一 `price_type` 的生效区间不重叠（重叠会导致优先级失效且不报错）。
  5. `snapshot_meta.refreshed_at` 表示当前态快照的刷新时间；查询前校验 `now - refreshed_at <= snapshot_max_age_hours`（默认 24）。
  6. 超龄时不返回数据，抛 `E_SNAPSHOT_STALE`，`ToolResult.snapshot_version` 返回 `refreshed_at` 原值以便排查。
- **违反后果**：静默失效 —— 用过期快照回答"当前在售价"与业务事实不符，且用户无感知；版本优先级写错时则表现为"数字对但版本错"，同样不报错。
- **守护测试**：`tests/integration/test_tools_sqlite.py::test_stale_snapshot_fails_closed`、`tests/integration/test_tools_sqlite.py::test_view_prefers_promo`
- **变更要求**：改时间格式需同步 `seed.py`、前端时间展示与评测期望。

### 契约：C5 租户注入

- **涉及模块**：`app/main.py`（请求上下文）与全部工具实现
- **规则**：
  1. `tenant_id` 只能来自 `X-Tenant-Id` 请求头（生产替换为 JWT claim），经 `RequestContext` 传给工具。
  2. 任何工具参数模型中都**不得**出现 `tenant_id`；出现即 `E_ARG_INVALID`（`extra="forbid"`）。
  3. 所有 SQL 必须带 `WHERE tenant_id = ?`，参数位置固定为第一个。
- **违反后果**：报错（`E_ARG_INVALID`）；若被绕过则静默失效 —— 跨租户数据泄露不会报错。
- **守护测试**：`tests/unit/test_schemas.py::test_tenant_id_not_accepted`
- **变更要求**：新增工具必须复用 `ToolContext.tenant_id`，禁止新增租户参数。

### 契约：C6 错误码表

- **涉及模块**：`app/errors.py`、`app/tools/impl.py`、`app/main.py`、前端 `useChat.ts`
- **规则**：
  1. 错误码唯一，且**每个码只有一个含义**，禁止复用。
  2. 面向用户只展示 `user_message`（中文），内部码只进日志与审计。
  3. HTTP 200 的三类为**工具级错误**：通过 `ToolResult.error_code` 回写给模型，SSE 流不中断；其余为**请求级错误**：直接终止，SSE 以 `error` 事件收尾（见 C11）。

| 错误码 | HTTP | 触发场景 | 用户文案 | 处置建议 |
|---|---|---|---|---|
| `E_ARG_INVALID` | 422 | 枚举非法、越界、互斥参数、未知字段 | 这个查询条件我还不支持，可以换个说法吗 | 修正参数后重试 |
| `E_UNAUTHENTICATED` | 401 | 缺少 `X-Tenant-Id`，或身份不可解析 | 请重新登录后再试 | 补请求头 / 重新登录 |
| `E_TENANT_FORBIDDEN` | 403 | 已认证但无权访问该租户，或 AI 能力未开通 | 你没有查询该范围数据的权限 | 联系管理员 |
| `E_ENTITY_AMBIGUOUS` | 200 | 实体解析出多个候选 | 找到多个匹配项，你指的是哪一个 | 由模型追问 |
| `E_ENTITY_NOT_FOUND` | 200 | 实体解析 0 候选 | 没有找到对应的商品或区域 | 让用户换关键词 |
| `E_RANGE_UNSUPPORTED` | 200 | 请求趋势/同比/环比，或时间跨度超过 90 天 | 目前支持查询一段时间的明细，趋势分析还不支持 | 缩小时间范围或改问明细 |
| `E_SNAPSHOT_STALE` | 503 | 快照超龄或未刷新 | 数据正在更新，请稍后再试 | 等待刷新 |
| `E_UPSTREAM_FAILED` | 502 | 模型或数据库异常 | 服务暂时不可用，请稍后再试 | 重试/查看日志 |

- **违反后果**：静默失效 —— 场景 A 与 B 共用同一码时，排查方向会持续跑偏（把"快照过期"误判为"没有数据"）。
- **守护测试**：`tests/unit/test_errors.py::test_error_codes_unique_and_mapped`
- **变更要求**：新增错误码必须同时补本表、`ErrorCode` 枚举、前端文案映射，否则 `test_error_codes_unique_and_mapped` 失败。

### 契约：C7 聚合白名单

- **涉及模块**：`app/query/whitelist.py` 与 `app/tools/schemas.py`、`eval/cases` 期望值
- **规则**：
  1. 合法组合必须**恰好**等于下表，表外组合一律 `E_ARG_INVALID`：

| dataset | 允许 dimension | 允许 metric | 允许 aggregation |
|---|---|---|---|
| `current_price` | `product` `category` `currency` | `price` | `avg` `min` `max` `count` |
| `orders` | `region` `product` `month` | `amount` | `sum` `avg` `min` `max` |
| `orders` | `region` `product` `month` | `qty` | `sum` `avg` |
| `orders` | `region` `product` `month` | `order_count` | `count` |

  2. 维度与指标必须来自同一 dataset；`orders.month` 使用 `substr(created_at,1,7)` 派生，不落库。
  3. SQL 由代码拼装，**只拼接白名单常量**，用户值全部走占位符。
- **违反后果**：报错（合法组合表由校验函数统一判定）；若漏校验则静默失效 —— 产生口径错误的数字，比无数据更危险。
- **守护测试**：`tests/unit/test_whitelist.py::test_every_combination_allowed_or_rejected`
- **变更要求**：扩白名单需同步改表、枚举、`eval` 期望与前端图表可选项。

### 契约：C8 完整性与分页

- **涉及模块**：`app/tools/impl.py` 与系统提示词、前端展示
- **规则**：
  1. `limit` 默认 20，范围 `1..200`，越界 `E_ARG_INVALID`。
  2. `complete = (len(rows) < limit)`；返回行数等于 `limit` 时必须置 `False`，不得声称"全量"。
  3. 系统提示词必须写入：「当 `complete=false` 时，回答中不得使用『全部/所有/共』等全称表述」。
- **违反后果**：静默失效 —— 模型把一页数据说成全集，用户据此做决策。
- **守护测试**：`tests/unit/test_whitelist.py::test_complete_flag_boundary`
- **变更要求**：改 `limit` 边界需同步提示词与前端"仅显示前 N 条"文案。

### 契约：C9 证据绑定

- **涉及模块**：`app/contracts/evidence.py`（服务端）与 `web/src/lib/evidence.ts`（前端）
- **规则**：
  1. `ChartSpec.evidence` 必须含 `call_id`、`query_fingerprint`、`result_hash`，三者缺一即拒绝。
  2. 绑定校验四条件：`call_id` 属于本轮已完成的调用；`query_fingerprint` 与该调用一致；`result_hash` 与该调用结果一致；`rows` 的 `label` 集合是该调用返回维度取值的子集。
  3. 校验分层：条件 1–3 **前后端各自校验**（前端依据 C11 的 `tool_result` 事件）；条件 4 只有服务端能校验，前端不持有结果行。
  4. 校验失败**只**丢弃该图表块，正文与其它图表照常渲染。
- **违反后果**：静默失效 —— 不校验则模型抄错数字/跨轮复用旧数据时，图表看起来完全正常。
- **守护测试**：`tests/unit/test_evidence.py::test_reject_*`（5 个用例）
- **变更要求**：字段名改动必须前后端同时改，否则所有图表降级（表现为"功能突然全坏"）。

### 契约：C10 工具名与中文动作映射

- **涉及模块**：`app/tools/names.py` 与 `web/src/types.ts`、`app/runtime/events.py`
- **规则**：
  1. 工具名 → 中文动作唯一映射：`resolve_entity`→「正在核对业务对象」、`query_current_price`→「正在查询当前售价」、`query_orders`→「正在查询订单」、`analyze_current_data`→「正在分析当前数据」。
  2. 前端**只**展示中文动作，禁止展示工具名、原始参数、call_id、SQL、trace id。
- **违反后果**：静默失效 —— 内部实现细节泄漏到用户界面（评审已明确不接受）。
- **守护测试**：`tests/unit/test_errors.py::test_tool_name_display_mapping_complete`
- **变更要求**：新增工具必须同时补映射，否则守护测试失败。

### 契约：C11 SSE 事件契约

- **涉及模块**：`app/runtime/events.py` 与 `web/src/useChat.ts`
- **规则**：
  1. 事件名固定 8 种（`meta`、`tool_status`、`tool_result`、`text_delta`、`chart`、`final`、`error`、`done`）。顺序约束：`meta` 必为首个；`tool_result` 必须先于引用它的 `chart`；`error` 与 `done` 互斥且必为最后一个。
  2. 每个事件按固定格式输出：`event:` + 空格 + 事件名 + 换行 + `data:` + 空格 + 单行 JSON + 空行；`data` 中不得含裸换行。
  3. `final` 事件的 `content` 是**定稿**，前端必须用它整体替换流式草稿，不得拼接。
  4. `tool_result` 只携带证据身份（`call_id`、`tool`、`query_fingerprint`、`result_hash`、`row_count`、`complete`），**不得**携带 `data`，否则前端会持有全量业务数据，破坏最小披露。
- **违反后果**：静默失效 —— 前端拼错事件名时不报错，只是界面永远空白或重复文本。
- **守护测试**：`tests/integration/test_chat_sse.py::test_event_order_and_names`
- **变更要求**：改事件名需同步前端与本文第 6.4 节。

### 契约：C12 意图策略与工具可见性同源

- **涉及模块**：`app/policy.py` 与 `app/tools/registry.py`
- **规则**：
  1. `PolicyDecision.allowed_tools` 只能是 `registry.TOOLS` 中的名字；构造 registry 时校验，非法即启动失败。
  2. 命中聚合/图表/比较/排名意图时，`allowed_tools` 必须排除 `query_current_price` 与 `query_orders`（强制走 `analyze_current_data`）。
  3. 动作词表与匹配规则集中在本文件，不得散落到提示词里形成第二份口径。
  4. 时间窗：`query_orders` 允许 `date_from`/`date_to`，跨度 ≤ 90 天；仅「趋势 / 走势 / 同比 / 环比 / 对比去年 / 近半年变化」这类需要时间序列能力的问题判 `unsupported`。
- **违反后果**：静默失效 —— 模型用明细页自行聚合，得到"看起来对"的错误口径。
- **守护测试**：`tests/unit/test_policy.py::test_aggregate_intent_hides_detail_tools`
- **变更要求**：扩意图规则需同步 `eval/cases` 里对应的路径断言。

---

## 6. 数据结构与接口定义

### 6.1 数据库（`db/schema.sql`）

```sql
PRAGMA journal_mode = WAL;

-- 品类主数据（"数码类"这类口语词先经 resolve_entity 映射到这里）
CREATE TABLE IF NOT EXISTS categories (
  id        TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  name      TEXT NOT NULL,
  UNIQUE (tenant_id, name)
);

CREATE TABLE IF NOT EXISTS products (
  id          TEXT PRIMARY KEY,
  tenant_id   TEXT NOT NULL,
  name        TEXT NOT NULL,
  category_id TEXT NOT NULL REFERENCES categories(id),
  UNIQUE (tenant_id, name)
);

-- 收货区域（订单维度）
CREATE TABLE IF NOT EXISTS regions (
  id        TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  name      TEXT NOT NULL,
  UNIQUE (tenant_id, name)
);

-- 价格版本：日常价 / 大促价，带审批状态与生效区间
CREATE TABLE IF NOT EXISTS price_versions (
  id             TEXT PRIMARY KEY,
  tenant_id      TEXT NOT NULL,
  product_id     TEXT NOT NULL REFERENCES products(id),
  price_cents    INTEGER NOT NULL CHECK (price_cents >= 0),
  currency       TEXT NOT NULL DEFAULT 'CNY',
  price_type     TEXT NOT NULL CHECK (price_type IN ('regular','promo')),
  status         TEXT NOT NULL CHECK (status IN ('draft','approved','revoked')),
  effective_from TEXT NOT NULL,
  effective_to   TEXT
);

CREATE TABLE IF NOT EXISTS orders (
  id           TEXT PRIMARY KEY,
  tenant_id    TEXT NOT NULL,
  product_id   TEXT NOT NULL REFERENCES products(id),
  region_id    TEXT NOT NULL REFERENCES regions(id),
  qty          INTEGER NOT NULL CHECK (qty > 0),
  amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
  created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS snapshot_meta (
  id           INTEGER PRIMARY KEY CHECK (id = 1),
  refreshed_at TEXT NOT NULL
);

-- 唯一"当前态"来源：模型与工具只能读这个视图，读不到历史版本
-- 同一商品存在多个生效版本时，按 大促价 > 日常价 > 生效时间最新 取唯一一行
CREATE VIEW IF NOT EXISTS v_current_price AS
SELECT version_id, tenant_id, product_id, product_name, category_id, category,
       price_cents, currency, price_type, effective_from
FROM (
  SELECT pv.id             AS version_id,
         pv.tenant_id      AS tenant_id,
         pv.product_id     AS product_id,
         p.name            AS product_name,
         p.category_id     AS category_id,
         c.name            AS category,
         pv.price_cents    AS price_cents,
         pv.currency       AS currency,
         pv.price_type     AS price_type,
         pv.effective_from AS effective_from,
         ROW_NUMBER() OVER (
           PARTITION BY pv.tenant_id, pv.product_id
           ORDER BY CASE pv.price_type WHEN 'promo' THEN 0 ELSE 1 END,
                    pv.effective_from DESC
         ) AS rn
  FROM price_versions pv
  JOIN products   p ON p.id = pv.product_id
  JOIN categories c ON c.id = p.category_id
  WHERE pv.status = 'approved'
    AND pv.effective_from <= strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
    AND (pv.effective_to IS NULL
         OR pv.effective_to > strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
) WHERE rn = 1;

CREATE INDEX IF NOT EXISTS idx_orders_tenant_created ON orders(tenant_id, created_at);
CREATE INDEX IF NOT EXISTS idx_pv_tenant_product    ON price_versions(tenant_id, product_id);
```

### 6.2 核心 Python 模型（`app/tools/schemas.py`）

```python
class Dataset(str, Enum):     current_price = "current_price"; orders = "orders"
class Dimension(str, Enum):   product = "product"; category = "category"; currency = "currency"
                              region = "region"; month = "month"
class Metric(str, Enum):      price = "price"; amount = "amount"; qty = "qty"; order_count = "order_count"
class Aggregation(str, Enum): avg = "avg"; sum = "sum"; min = "min"; max = "max"; count = "count"
class EntityType(str, Enum):  product = "product"; region = "region"; category = "category"

class ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

class ResolveEntityArgs(ToolArgs):
    keyword: str = Field(min_length=1, max_length=32)
    entity_type: EntityType

class QueryCurrentPriceArgs(ToolArgs):
    product_id: str | None = Field(default=None, pattern=r"^p_\d{3}$")
    category_id: str | None = Field(default=None, pattern=r"^c_\d{3}$")
    limit: int = Field(default=20, ge=1, le=200)

class QueryOrdersArgs(ToolArgs):
    region_id: str | None = Field(default=None, pattern=r"^r_\d{3}$")
    date_from: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    date_to: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    limit: int = Field(default=20, ge=1, le=200)

class AnalyzeCurrentDataArgs(ToolArgs):
    dataset: Dataset
    dimension: Dimension
    metric: Metric
    aggregation: Aggregation
    limit: int = Field(default=20, ge=1, le=200)

TOOL_ARG_MODELS: dict[str, type[ToolArgs]] = {
    "resolve_entity": ResolveEntityArgs,
    "query_current_price": QueryCurrentPriceArgs,
    "query_orders": QueryOrdersArgs,
    "analyze_current_data": AnalyzeCurrentDataArgs,
}
```

### 6.3 ToolResult 与 ChartSpec

```python
class ToolResult(BaseModel):
    call_id: str                 # call_ 前缀 + 8 位 hex，仅服务端生成
    tool: str
    args_normalized: dict[str, Any]
    query_fingerprint: str       # 64 位 hex
    result_hash: str             # 64 位 hex，空结果也有稳定哈希
    snapshot_version: str        # UTC ISO8601
    row_count: int
    complete: bool
    data: list[dict[str, Any]]
    error_code: str | None = None      # 见 C6
    user_message: str | None = None

class ChartEvidence(BaseModel):
    call_id: str
    query_fingerprint: str
    result_hash: str

class ChartSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chart_type: Literal["bar", "line", "pie", "table"]
    title: str = Field(max_length=60)
    dimension: str
    metric: str
    unit: str = ""
    precision: int = Field(default=2, ge=0, le=4)
    rows: list[dict[str, Any]]        # [{"label": "华东", "value": 123.45}]
    evidence: ChartEvidence | None = None   # 缺失时由 C9 判 missing_evidence
```

模型输出 `ChartSpec` 的方式：在正文里放一个围栏代码块，语言标记为 `chart`。Runtime 用 `extract_chart_specs(content: str) -> tuple[str, list[ChartSpec]]` 提取并剥离该块（返回纯文本 + 图表列表），再逐个走 C9 校验。

### 6.4 HTTP 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 前端静态页（`web/dist` 存在时挂载 StaticFiles；不存在则 404） |
| GET | `/health` | 返回 `{"status":"ok","version":"0.1.0"}` |
| POST | `/api/chat` | 入参 `{"session_id": "s_1", "message": "...", "history": [...]}`（`history` 可选，承载前端多轮上下文），返回 `text/event-stream` |

请求头：`X-Tenant-Id: t_acme`（缺失 → 401 `E_UNAUTHENTICATED`；该租户无权 → 403 `E_TENANT_FORBIDDEN`）。

SSE 事件：

| event | data 结构 | 说明 |
|---|---|---|
| `meta` | `{"session_id":"s_1","turn_id":"t_1"}` | 首个事件 |
| `tool_status` | `{"action":"正在查询当前售价"}` | 中文动作，见 C10 |
| `tool_result` | `{"call_id":"call_00000001","tool":"analyze_current_data","query_fingerprint":"<64hex>","result_hash":"<64hex>","row_count":3,"complete":true}` | 证据身份，不含业务数据（C11） |
| `text_delta` | `{"text":"..."}` | 增量文本 |
| `chart` | `ChartSpec` | 已通过服务端证据校验 |
| `final` | `{"content":"...","chart_count":1}` | 定稿，前端整体替换 |
| `error` | `{"code":"E_...","message":"..."}` | 与 `done` 互斥 |
| `done` | `{"turn_id":"t_1"}` | 最后一个事件 |

### 6.5 错误响应（非流式）

```json
{"code": "E_TENANT_FORBIDDEN", "message": "你没有查询该范围数据的权限"}
```

---

## 7. 目录结构

> 相对仓库根目录 `D:\agent_learn\project\NL2BI_Agent`。`data/`、`eval/report.json`、`node_modules/`、`web/dist/` 为生成物，不纳入版本控制。

```
.
├─ DEV_SPEC.md
├─ README.md
├─ pyproject.toml
├─ .env.example
├─ .gitignore
├─ NL2BI_项目方案与简历.md          # 已存在（规划稿，非实现依据）
├─ .github/workflows/ci.yml
├─ tools/spec_lint.py               # 已存在（文档一致性校验）
├─ app/
│  ├─ __init__.py                   # __version__ = "0.1.0"
│  ├─ main.py                       # create_app()
│  ├─ config.py                     # Settings / get_settings()
│  ├─ errors.py                     # AppError / ErrorCode
│  ├─ policy.py                     # decide()
│  ├─ prompts.py                    # SYSTEM_PROMPT / build_tool_descriptions()
│  ├─ contracts/
│  │  ├─ __init__.py
│  │  ├─ canonical.py               # canonical_json / normalize_arguments / query_fingerprint / result_hash
│  │  └─ evidence.py                # verify_chart_spec()
│  ├─ llm/
│  │  ├─ __init__.py
│  │  ├─ base.py                    # ChatModel Protocol / Message / ToolCall / ModelReply
│  │  ├─ fake.py                    # FakeModel（确定性脚本）
│  │  └─ openai_compat.py           # OpenAICompatModel
│  ├─ runtime/
│  │  ├─ __init__.py
│  │  ├─ events.py                  # SSEEvent / to_sse()
│  │  ├─ context.py                 # build_context()
│  │  └─ loop.py                    # run_turn()
│  ├─ tools/
│  │  ├─ __init__.py
│  │  ├─ names.py                   # TOOL_DISPLAY
│  │  ├─ schemas.py
│  │  ├─ registry.py                # TOOLS / list_tools() / registry_version()
│  │  └─ impl.py                    # run_tool()
│  └─ query/
│     ├─ __init__.py
│     ├─ sqlite.py                  # connect_ro / assert_snapshot_fresh / 查询函数
│     └─ whitelist.py               # ALLOWED_COMBOS / build_aggregate_sql()
├─ db/
│  ├─ __init__.py
│  ├─ schema.sql
│  └─ seed.py                       # apply_schema() / seed()
├─ eval/
│  ├─ README.md                     # 用例字段说明
│  ├─ cases/*.json                  # 30 条 golden set
│  ├─ cases/bad/*.json              # 10 条证据注入样本
│  ├─ gen_cases.py                  # 生成用例的一次性脚本
│  ├─ run.py                        # python eval/run.py
│  └─ baseline.md                   # 调优前后指标（T23 产出）
├─ web/
│  ├─ package.json
│  ├─ tsconfig.json
│  ├─ vite.config.ts
│  ├─ index.html
│  └─ src/
│     ├─ main.tsx
│     ├─ App.tsx
│     ├─ types.ts
│     ├─ useChat.ts
│     ├─ lib/evidence.ts
│     └─ components/
│        ├─ ChatPanel.tsx
│        └─ ChartBlock.tsx
├─ tests/
│  ├─ conftest.py
│  ├─ spec/test_dev_spec.py
│  ├─ unit/test_canonical.py
│  ├─ unit/test_schemas.py
│  ├─ unit/test_errors.py
│  ├─ unit/test_whitelist.py
│  ├─ unit/test_policy.py
│  ├─ unit/test_evidence.py
│  ├─ unit/test_context.py
│  ├─ unit/test_dotenv.py
│  ├─ unit/test_tool_loop_pairing.py
│  ├─ integration/test_tools_sqlite.py
│  ├─ integration/test_chat_sse.py
│  ├─ integration/test_static_mount.py
│  └─ eval/test_cases_schema.py
└─ data/                            # 生成物：nl2bi.db
```

---

## 8. 任务列表

> 所有命令均在仓库根目录执行。任务卡按依赖顺序排列，可并行的已在「前置依赖」中标注。

#### M0 基座（目标：`参数 → 查询 → 结果` 可跑通，无 LLM）

### T01：项目骨架与配置

- **目标**：建立可导入的包结构、统一配置入口与 `/health` 探针。
- **前置依赖**：无
- **修改文件**：`pyproject.toml`（新增）、`app/__init__.py`（新增）、`app/config.py`（新增）、`app/main.py`（新增）、`.env.example`（新增）、`.gitignore`（新增）
- **实现类/函数**：`app/config.py::class Settings(BaseModel)`（字段见下）+ `get_settings() -> Settings`；`app/main.py::create_app() -> FastAPI`。
  `Settings` 字段与默认值：`db_path="data/nl2bi.db"`、`llm_base_url="https://api.deepseek.com/v1"`、`llm_api_key=""`、`llm_model="deepseek-chat"`、`max_llm_steps=6`、`snapshot_max_age_hours=24`、`history_window_turns=8`、`tool_result_max_chars=4000`。
- **验收标准**：`python -m pytest tests/unit/test_schemas.py -q -k config_defaults` 通过；`GET /health` 返回 200 且 body 为 `{"status":"ok","version":"0.1.0"}`。
- **测试方法**：`python -c "from app.main import create_app; from fastapi.testclient import TestClient; print(TestClient(create_app()).get('/health').json())"`
- **实测**：`python -c "from app.main import create_app; from fastapi.testclient import TestClient; print(TestClient(create_app()).get('/health').json())"` → 通过（{'status': 'ok', 'version': '0.1.0'}）

### T02：数据库 Schema 与种子数据

- **目标**：建库、灌入 2 个租户的假数据，`v_current_price` 能正确排除历史版本。
- **前置依赖**：T01
- **修改文件**：`db/schema.sql`（新增）、`db/seed.py`（新增）、`tests/conftest.py`（新增）
- **实现类/函数**：`db/seed.py::apply_schema(conn: sqlite3.Connection) -> None`；`seed(db_path: str, *, tenant_ids: tuple[str, ...] = ("t_acme", "t_globex"), reset: bool = False) -> None`。
  造数规模：每租户 3 品类 × 4 商品 = 12 商品、4 区域；每商品 2 个版本（1 个已过期的大促价、1 个当前生效的日常价）→ 每租户 24 条 `price_versions`（全库 48 条）；另对每租户 2 个商品额外插入**生效中的大促价**（用于验证视图的优先级规则）；每租户订单 200 条，`created_at` 覆盖近 3 个月。
- **验收标准**：`python -m pytest tests/integration/test_tools_sqlite.py -q -k view_current_only` 通过；`sqlite3 data/nl2bi.db "select count(*) from v_current_price"` 输出 `24`（每租户 12 商品 × 2 租户；2 个商品叠加大促价后仍只占 1 行，行数不增加）；同一商品的大促价与日常价同时生效时，视图只返回 `price_type='promo'` 的一行（由 `tests/integration/test_tools_sqlite.py::test_view_prefers_promo` 守护）。
- **测试方法**：`python -m pytest tests/integration/test_tools_sqlite.py -q -k view_current_only`
- **实测**：`python -m pytest tests/integration/test_tools_sqlite.py -q -k view_current_only` → 通过（1 passed）

### T03：错误类型与错误码

- **目标**：把 C6 的错误码表落成唯一枚举与异常类型，禁止散落字符串。
- **前置依赖**：T01
- **修改文件**：`app/errors.py`（新增）、`tests/unit/test_errors.py`（新增）
- **实现类/函数**：`class ErrorCode(str, Enum)`（8 个成员，值与 C6 表完全一致）；`class AppError(Exception)`（`code: ErrorCode`、`user_message: str`、`http_status: int`、`detail: str = ""`）；`def to_tool_error(exc: AppError) -> dict[str, str]`；`def to_http_error(exc: AppError) -> JSONResponse`。
- **验收标准**：`python -m pytest tests/unit/test_errors.py -q` 通过；两个不同场景抛出的 `AppError` 其 `.code` 不相等且 `.user_message` 不同（对应 C6「报错可区分」）。
- **测试方法**：`python -m pytest tests/unit/test_errors.py -q`
- **实测**：`python -m pytest tests/unit/test_errors.py -q` → 通过（5 passed）

### T04：契约模块（规范化 / 指纹 / 结果哈希）

- **目标**：实现 C1、C2，且被工具层与证据层共用同一份代码。
- **前置依赖**：T01
- **修改文件**：`app/contracts/__init__.py`（新增）、`app/contracts/canonical.py`（新增）、`tests/unit/test_canonical.py`（新增）
- **实现类/函数**：`canonical_json(obj: Any) -> str`；`normalize_arguments(tool: str, raw: dict[str, Any]) -> dict[str, Any]`；`query_fingerprint(tool: str, normalized_args: dict[str, Any]) -> str`；`result_hash(rows: Sequence[Mapping[str, Any]]) -> str`；`new_call_id(seq: int) -> str`（`f"call_{seq:08x}"`）。
- **验收标准**：`python -m pytest tests/unit/test_canonical.py -q` 通过；同一参数不同键序、不同 `None` 字段位置得到同一 64 位 hex 指纹；空列表的 `result_hash` 稳定且非空。
- **测试方法**：`python -m pytest tests/unit/test_canonical.py -q`
- **实测**：`python -m pytest tests/unit/test_canonical.py -q` → 通过（8 passed）

### T05：工具入参 Schema

- **目标**：把 4 个工具的入参锁成 Pydantic 模型，非法状态不可表示。
- **前置依赖**：T03、T04
- **修改文件**：`app/tools/__init__.py`（新增）、`app/tools/schemas.py`（新增）、`tests/unit/test_schemas.py`（新增）
- **实现类/函数**：见 6.2 节；另加 `def validate_args(tool: str, raw: dict[str, Any]) -> BaseModel`（未知工具 → `AppError(E_ARG_INVALID)`）。
- **验收标准**：`python -m pytest tests/unit/test_schemas.py -q` 通过；`tenant_id`、`sql`、`table_name` 任一出现在入参中必抛 `E_ARG_INVALID`。
- **测试方法**：`python -m pytest tests/unit/test_schemas.py -q`
- **实测**：`python -m pytest tests/unit/test_schemas.py -q` → 通过（8 passed）

### T06：只读查询层与租户注入

- **目标**：所有读路径经统一函数，参数化 SQL、租户第一位、快照新鲜度前置校验。
- **前置依赖**：T02、T03、T04
- **修改文件**：`app/query/__init__.py`（新增）、`app/query/sqlite.py`（新增）、`tests/integration/test_tools_sqlite.py`（新增）
- **实现类/函数**：`connect_ro(db_path: str) -> sqlite3.Connection`（`mode=ro` URI）；`assert_snapshot_fresh(conn, *, max_age_hours: int, now: datetime | None = None) -> str`；`fetch_current_price(conn, *, tenant_id: str, product_id: str | None, category_id: str | None, limit: int) -> tuple[list[dict[str, Any]], bool]`；`fetch_orders(conn, *, tenant_id: str, region_id: str | None, date_from: str | None, date_to: str | None, limit: int) -> tuple[list[dict[str, Any]], bool]`；`resolve_entity(conn, *, tenant_id: str, keyword: str, entity_type: str) -> list[dict[str, str]]`。
- **验收标准**：`python -m pytest tests/integration/test_tools_sqlite.py -q` 通过；跨租户查询返回 0 行；`snapshot_meta.refreshed_at` 改为 48 小时前时抛 `E_SNAPSHOT_STALE`（降级句式）。
- **测试方法**：`python -m pytest tests/integration/test_tools_sqlite.py -q`
- **实测**：`python -m pytest tests/integration/test_tools_sqlite.py -q` → 通过（11 passed）

### T07：聚合白名单与 SQL 拼装

- **目标**：实现 C7、C8，非法组合必须在拼 SQL 之前被拒绝。
- **前置依赖**：T05、T06
- **修改文件**：`app/query/whitelist.py`（新增）、`tests/unit/test_whitelist.py`（新增）
- **实现类/函数**：`ALLOWED_COMBOS: dict[tuple[Dataset, Metric], frozenset[Aggregation]]`；`DATASET_DIMENSIONS: dict[Dataset, frozenset[Dimension]]`；`assert_allowed(spec: AnalyzeCurrentDataArgs) -> None`；`build_aggregate_sql(spec: AnalyzeCurrentDataArgs, *, tenant_id: str) -> tuple[str, list[Any]]`（SQL 文本中的表名/列名只能来自常量映射）。
- **验收标准**：`python -m pytest tests/unit/test_whitelist.py -q` 通过；对 C7 表格的 4 行 × 全部组合做参数化遍历，合法与非法判定与表完全一致。
- **测试方法**：`python -m pytest tests/unit/test_whitelist.py -q`
- **实测**：`python -m pytest tests/unit/test_whitelist.py -q` → 通过（5 passed）

### T08：四个工具实现

- **目标**：把查询层暴露为 4 个只读工具，返回 `ToolResult`（含指纹与哈希）。
- **前置依赖**：T04、T05、T06、T07
- **修改文件**：`app/tools/impl.py`（新增）、`tests/integration/test_tools_sqlite.py`（修改：追加 5 个用例）
- **实现类/函数**：`@dataclass(frozen=True) class ToolContext(db_path: str, tenant_id: str, seq: itertools.count)`；`run_tool(ctx: ToolContext, tool: str, raw_args: dict[str, Any]) -> ToolResult`；内部 `_dispatch(tool: str) -> Callable[..., tuple[list[dict], bool]]`。
- **验收标准**：`python -m pytest tests/integration/test_tools_sqlite.py -q` 通过；同一 `(tool, args)` 连续调用两次，`query_fingerprint` 相同、`call_id` 不同；空结果时 `result_hash` 非空且 `user_message` 走 `E_ENTITY_NOT_FOUND` 分支。
- **测试方法**：`python -m pytest tests/integration/test_tools_sqlite.py -q`
- **实测**：`python -m pytest tests/integration/test_tools_sqlite.py -q` → 通过（11 passed）

### T09：工具注册表与中文动作映射

- **目标**：注册表是工具名的唯一来源，`allowed_tools` 与之同源（C12 前置）。
- **前置依赖**：T05、T08
- **修改文件**：`app/tools/names.py`（新增）、`app/tools/registry.py`（新增）、`tests/unit/test_errors.py`（修改：追加映射完整性用例）
- **实现类/函数**：`TOOL_DISPLAY: dict[str, str]`（C10 的 4 条）；`@dataclass(frozen=True) class ToolSpec(name, description, args_model, handler)`；`TOOLS: tuple[ToolSpec, ...]`；`list_tools(allowed: frozenset[str]) -> list[dict[str, Any]]`（OpenAI tools 格式）；`registry_version() -> str`（对 name+schema 排序后哈希）。
- **验收标准**：`python -m pytest tests/unit/test_errors.py -q -k display_mapping` 通过；`len(TOOLS) == 4` 且每个 `TOOL_DISPLAY` 键都存在。
- **测试方法**：`python -m pytest tests/unit/test_errors.py -q -k display_mapping`
- **实测**：`python -m pytest tests/unit/test_errors.py -q -k display_mapping` → 通过（1 passed）

### T10：意图策略与工具可见性

- **目标**：实现 C12，聚合/图表意图下模型看不到明细工具。
- **前置依赖**：T09
- **修改文件**：`app/policy.py`（新增）、`tests/unit/test_policy.py`（新增）
- **实现类/函数**：`class Intent(str, Enum)`（`detail`、`aggregate`、`ambiguous`、`unsupported`）；`@dataclass(frozen=True) class PolicyDecision(intent: Intent, allowed_tools: frozenset[str], required_tools: frozenset[str], note: str)`；`decide(message: str) -> PolicyDecision`；命中「平均/合计/最多/排名/柱状图/占比」→ `aggregate`；命中「趋势/走势/同比/环比/对比去年」→ `unsupported`（`E_RANGE_UNSUPPORTED`）；「最近 N 天 / 本周 / 本月」照常放行明细工具，时间条件由 `date_from`/`date_to` 表达。
- **验收标准**：`python -m pytest tests/unit/test_policy.py -q` 通过；「华东各品类当前在售均价用柱状图」→ `allowed_tools` 不含 `query_orders`/`query_current_price`；「最近 7 天订单量」→ `intent=detail` 且 `allowed_tools` 含 `query_orders`；「近半年价格走势」→ `unsupported`。
- **测试方法**：`python -m pytest tests/unit/test_policy.py -q`
- **实测**：`python -m pytest tests/unit/test_policy.py -q` → 通过（6 passed）

#### M1 Agent Runtime（目标：模型能选工具并产出文本）

### T11：LLM 抽象与确定性假模型

- **目标**：把模型调用抽象成可替换 Protocol，测试不依赖网络。
- **前置依赖**：T05
- **修改文件**：`app/llm/__init__.py`（新增）、`app/llm/base.py`（新增）、`app/llm/fake.py`（新增）
- **实现类/函数**：`@dataclass class ToolCallRequest(call_id: str, name: str, arguments: dict[str, Any])`；`@dataclass class ModelReply(content: str, tool_calls: list[ToolCallRequest], finish_reason: str)`；`class ChatModel(Protocol): def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ModelReply`；`class FakeModel`（构造入参 `replies: list[ModelReply]`，按序返回，耗尽后抛 `AppError(E_UPSTREAM_FAILED)`）。
- **验收标准**：`python -m pytest tests/unit/test_schemas.py -q -k fake_model_scripted` 通过；同一份脚本两次运行输出完全一致（无随机）。
- **测试方法**：`python -m pytest tests/unit/test_schemas.py -q -k fake_model_scripted`
- **实测**：`python -m pytest tests/unit/test_schemas.py -q -k fake_model_scripted` → 通过（1 passed）

### T12：消息类型与 Tool Loop

- **目标**：手写主循环：模型 → 工具 → 回写 → 再模型，最多 `max_llm_steps` 次。
- **前置依赖**：T08、T10、T11
- **修改文件**：`app/runtime/__init__.py`（新增）、`app/runtime/events.py`（新增）、`app/runtime/loop.py`（新增）、`tests/unit/test_context.py`（新增）
- **实现类/函数**：`@dataclass class SSEEvent(name: str, data: dict[str, Any])`；`def to_sse(ev: SSEEvent) -> str`；`class TurnResult(BaseModel)`（`content`、`charts`、`tool_results`、`llm_calls`、`elapsed_ms`）；`def run_turn(*, model: ChatModel, ctx: ToolContext, decision: PolicyDecision, messages: list[dict], emit: Callable[[SSEEvent], None]) -> TurnResult`。
- **验收标准**：`python -m pytest tests/unit/test_context.py -q -k loop` 通过；工具报错时循环不中断，错误以 `ToolResult.error_code` 回写给模型；达到步数上限时返回 `E_UPSTREAM_FAILED` 而非死循环（超时句式）。
- **测试方法**：`python -m pytest tests/unit/test_context.py -q -k loop`
- **实测**：`python -m pytest tests/unit/test_context.py -q -k loop` → 通过（3 passed）

### T13：DeepSeek（OpenAI 兼容）适配器

- **目标**：真实模型可调用；无 Key 时不影响测试。
- **前置依赖**：T11
- **修改文件**：`app/llm/openai_compat.py`（新增）、`.env.example`（修改：补 `LLM_API_KEY` 说明）
- **实现类/函数**：`class OpenAICompatModel(base_url: str, api_key: str, model: str, timeout_s: float = 30.0)` 实现 `ChatModel.complete()`；内部 `_to_messages()`、`_to_tools()`、`_parse(response_json: dict) -> ModelReply`。
- **验收标准**：设置 `LLM_API_KEY` 后 `python -c "from app.llm.openai_compat import OpenAICompatModel; ..."` 返回非空 `content`；未设置时构造模型不抛异常，首次调用抛 `AppError(E_UPSTREAM_FAILED)` 且 `.detail` 含 `llm_api_key`（报错可区分）。
- **测试方法**：`python -m pytest tests/unit/test_schemas.py -q -k adapter_requires_key`
- **实测**：`python -m pytest tests/unit/test_schemas.py -q -k adapter_requires_key` → 通过（1 passed）

### T14：证据绑定校验

- **目标**：实现 C9，服务端与前端共用同一套判定。
- **前置依赖**：T04、T08
- **修改文件**：`app/contracts/evidence.py`（新增）、`tests/unit/test_evidence.py`（新增）
- **实现类/函数**：`@dataclass class BindingResult(ok: bool, reason: str)`；`verify_chart_spec(spec: ChartSpec, results: dict[str, ToolResult]) -> BindingResult`（`results` 以 `call_id` 为键，只含本轮已完成调用）。
- **验收标准**：`python -m pytest tests/unit/test_evidence.py -q` 通过（5 个拒绝用例 + 1 个通过用例）：篡改 `result_hash`、篡改 `query_fingerprint`、`call_id` 不属于本轮、`rows.label` 不在结果内、`evidence` 缺字段，全部 `ok=False` 且 `reason` 各不相同。
- **测试方法**：`python -m pytest tests/unit/test_evidence.py -q`
- **实测**：`python -m pytest tests/unit/test_evidence.py -q` → 通过（17 passed）

### T15：系统提示词与工具描述基线

- **目标**：把应为语言的规则（口径、边界、最小披露）写进 prompt，且不与代码规则重复。
- **前置依赖**：T09、T12
- **修改文件**：`app/prompts.py`（新增）
- **实现类/函数**：`SYSTEM_PROMPT: str`；`def build_tool_descriptions(allowed: frozenset[str]) -> list[dict[str, Any]]`；`CHART_RULES: str`（ChartSpec 字段说明 + "禁止输出 ECharts option"）。
- **验收标准**：`python -m pytest tests/unit/test_policy.py -q -k prompt_contains_boundaries` 通过；`SYSTEM_PROMPT` 含「complete=false 时不得使用『全部』」与「不得输出 SQL」两句原文。
- **测试方法**：`python -m pytest tests/unit/test_policy.py -q -k prompt_contains_boundaries`
- **实测**：`python -m pytest tests/unit/test_policy.py -q -k prompt_contains_boundaries` → 通过（1 passed）

#### M2 接口与前端（目标：浏览器闭环）

### T16：`POST /api/chat` SSE 接口

- **目标**：串起 鉴权 → 策略 → 循环 → SSE。
- **前置依赖**：T12、T13、T14、T15
- **修改文件**：`app/main.py`（修改）、`tests/integration/test_chat_sse.py`（新增）
- **实现类/函数**：`@app.post("/api/chat") async def chat(req: ChatRequest, request: Request) -> StreamingResponse`；`class ChatRequest(BaseModel)`（`session_id: str`、`message: str`）；`def _require_tenant(request: Request) -> str`。
- **验收标准**：`python -m pytest tests/integration/test_chat_sse.py -q` 通过；缺 `X-Tenant-Id` 返回 401 且 code 为 `E_UNAUTHENTICATED`；正常请求的首个事件为 `meta`、最后为 `done`，且 `final` 只出现一次（C11）。
- **测试方法**：`python -m pytest tests/integration/test_chat_sse.py -q`
- **实测**：`python -m pytest tests/integration/test_chat_sse.py -q` → 通过（7 passed）

### T17：前端聊天页与 SSE 消费

- **目标**：能输入问题并按事件流渲染。
- **前置依赖**：T16
- **修改文件**：`web/package.json`（新增）、`web/tsconfig.json`（新增）、`web/vite.config.ts`（新增）、`web/index.html`（新增）、`web/src/main.tsx`（新增）、`web/src/App.tsx`（新增）、`web/src/types.ts`（新增）、`web/src/useChat.ts`（新增）、`web/src/components/ChatPanel.tsx`（新增）
- **实现类/函数**：`useChat(baseUrl: string): { messages, send, streaming }`；`function parseSSE(chunk: string): SSEEvent[]`；`const TOOL_DISPLAY: Record<string, string>`（与 C10 一致）。
- **验收标准**：`cd web && npm run build` 成功；浏览器输入「华东各品类当前在售均价，柱状图」后，界面依次出现中文动作与最终回答，控制台无报错。
- **测试方法**：`cd web && npm run build`
- **实测**：`cd web && npm run build` → 通过（tsc --noEmit 0 错误；vite build 1.96s，exit 0）

### T18：ChartSpec 渲染与降级

- **目标**：ECharts 只吃 `ChartSpec`，证据不符则降级为文本。
- **前置依赖**：T14、T17
- **修改文件**：`web/src/lib/evidence.ts`（新增）、`web/src/components/ChartBlock.tsx`（新增）、`web/src/types.ts`（修改）
- **实现类/函数**：`verifyChartSpec(spec: ChartSpec, results: Record<string, { query_fingerprint: string; result_hash: string }>): { ok: boolean; reason: string }`；`function toEChartsOption(spec: ChartSpec): EChartsOption`；`ChartBlock` 组件（props：`spec`、`results`）。
- **验收标准**：`cd web && npm run build` 成功；把 `result_hash` 改一个字符后，该图表块显示「数据校验未通过，已切换为文本」，其余内容不受影响。
- **测试方法**：`cd web && npm run build`
- **实测**：`cd web && npm run build` → 通过（tsc --noEmit 0 错误；vite build 1.96s，exit 0）

#### M3 多轮与评测（目标：可回归、可量化）

### T19：多轮上下文窗口与工具结果裁剪

- **目标**：最近 `history_window_turns` 轮 + 单条工具结果截断，控制 token。
- **前置依赖**：T12
- **修改文件**：`app/runtime/context.py`（新增）、`tests/unit/test_context.py`（修改：追加 3 个用例）
- **实现类/函数**：`def build_context(*, history: list[dict[str, Any]], window_turns: int, max_chars: int, system_prompt: str) -> list[dict[str, Any]]`；`def truncate_tool_result(content: str, max_chars: int) -> str`（截断处追加 `"...[已截断]"`，并在返回值上保留 `call_id`）。
- **验收标准**：`python -m pytest tests/unit/test_context.py -q` 通过；历史 20 轮时输出只含最近 8 轮；超长工具结果被截断且 `call_id` 保留（多轮连续性）。
- **测试方法**：`python -m pytest tests/unit/test_context.py -q`
- **实测**：`python -m pytest tests/unit/test_context.py -q` → 通过（6 passed）

### T20：Golden Set（30 条）

- **目标**：覆盖 5 类场景，且期望值来自 oracle 查询而非手写猜测。
- **前置依赖**：T08、T10
- **修改文件**：`eval/cases/*.json`（新增 30 个）、`eval/gen_cases.py`（新增）、`tests/eval/test_cases_schema.py`（新增）、`eval/README.md`（新增）
- **实现类/函数**：用例 JSON 结构 `{"id","tenant_id","messages":[...],"expect":{"tools_must","tools_forbid","oracle_sql","chart"}}`（`messages` 为 1–2 条，双轮用于歧义追问）；`tests/eval/test_cases_schema.py::test_all_cases_valid()`。
- **验收标准**：`python -m pytest tests/eval/test_cases_schema.py -q` 通过；`python -c "import json,glob;print(len(glob.glob('eval/cases/*.json')))"` 输出 `30`；其中单轮 20 条、双轮 10 条（歧义追问），每类场景至少 4 条。
- **测试方法**：`python -m pytest tests/eval/test_cases_schema.py -q`
- **实测**：`python -m pytest tests/eval/test_cases_schema.py -q` → 通过（10 passed）

### T21：评测执行器

- **目标**：一条命令算出 pass@1、平均 LLM 往返次数、P95 延迟，并输出可复现报告。
- **前置依赖**：T16、T20
- **修改文件**：`eval/run.py`（新增）、`eval/baseline.md`（新增：空模板）、`tests/eval/test_cases_schema.py`（修改）
- **实现类/函数**：`@dataclass class CaseResult(case_id, passed, failures: list[str], llm_calls, elapsed_ms, tool_names)`；`def run_case(case: dict, model: ChatModel, ctx: ToolContext) -> CaseResult`；`def summarize(results: list[CaseResult]) -> dict[str, float]`；`main(argv) -> int`。
- **验收标准**：`python eval/run.py --cases eval/cases --out eval/report.json` 退出码 0 且报告含 `pass_rate`、`avg_llm_calls`、`p95_latency_ms` 三个键；同一输入连跑两次 `pass_rate` 相同（幂等）。
- **测试方法**：`python eval/run.py --cases eval/cases --out eval/report.json`
- **实测**：`python eval/run.py --cases eval/cases --out eval/report.json` → 通过（pass 30/30 rate=1.0 llm_calls=1.73 p95=3ms）

### T22：证据注入坏样本（10 条）

- **目标**：证明 C9 的防线真的能挡住"模型编数字"。
- **前置依赖**：T14、T18
- **修改文件**：`eval/cases/bad/*.json`（新增 10 个）、`tests/unit/test_evidence.py`（修改：追加参数化用例）
- **实现类/函数**：坏样本结构 `{"id","kind","mutation","expect_reason"}`；`kind ∈ {tampered_value, swapped_call_id, cross_turn_reuse, mixed_sources, missing_evidence}`。
- **验收标准**：`python -m pytest tests/unit/test_evidence.py -q -k bad_cases` 通过（10 passed）；`python eval/run.py --cases eval/cases/bad --expect-reject` 输出 `rejected 10/10`。
- **测试方法**：`python -m pytest tests/unit/test_evidence.py -q -k bad_cases`
- **实测**：`python -m pytest tests/unit/test_evidence.py -q -k bad_cases` → 通过（11 passed）

### T23：调优基线与变更记录

- **目标**：把"改了什么、指标怎么变"落成可对照的基线表，供后续迭代判断收益。
- **前置依赖**：T21、T22
- **修改文件**：`eval/baseline.md`（修改）
- **实现类/函数**：无（文档任务）；但必须包含三轮记录，每轮列 `pass_rate`、`avg_llm_calls`、`p95_latency_ms`、改动摘要。
- **验收标准**：`eval/baseline.md` 含 ≥3 行数据行且每行 3 个指标齐全；`grep -c "^| R" eval/baseline.md` 输出 ≥3。
- **测试方法**：`python -c "import pathlib,re;t=pathlib.Path('eval/baseline.md').read_text(encoding='utf-8');print(len(re.findall(r'^\\| R',t,re.M)))"`
- **实测**：`python -c "... len(re.findall(r'^\| R', ...))"` → 通过（3 轮基线记录）

---

## 9. 接线与收口任务

> 组件之间不会自己连起来。以下任务不属于任何单个组件，必须单独验收。

### W01：验收命令实跑与输出回填

- **目标**：把第 8 章所有「验收标准」中的命令真正跑一遍，失败即修实现，修完把真实输出回填到 `DEV_SPEC.md` 的对应任务卡。
- **前置依赖**：T01–T23 全部完成
- **修改文件**：`DEV_SPEC.md`（修改：回填实测输出与版本号）
- **实现类/函数**：无（流程任务）
- **验收标准**：`DEV_SPEC.md` 中不存在未执行的验收命令；文档状态由「草案」改为「生效」；自检第 14 章「可执行」项为通过。
- **测试方法**：`python tools/spec_lint.py DEV_SPEC.md`
- **实测**：`python tools/spec_lint.py DEV_SPEC.md` → 通过（RESULT: PASS）

### W02：入口与打包真实可启动

- **目标**：`uvicorn app.main:app` 与 `npm run dev` 都能真启动，不是空壳。
- **前置依赖**：T16、T17
- **修改文件**：`README.md`（新增）、`web/package.json`（修改）、`pyproject.toml`（修改）、`.github/workflows/ci.yml`（新增）、`tests/spec/test_dev_spec.py`（新增）
- **实现类/函数**：`tests/spec/test_dev_spec.py::test_entrypoints_are_real()`（实际 `subprocess` 启动 uvicorn 并请求 `/health`）
- **验收标准**：`python -m pytest tests/spec/test_dev_spec.py -q -k entrypoints` 通过；`python -m uvicorn app.main:app --port 8000` 后 `curl http://127.0.0.1:8000/health` 返回 200。
- **测试方法**：`python -m pytest tests/spec/test_dev_spec.py -q -k entrypoints`
- **实测**：`python -m pytest tests/spec -q -k entrypoints` → 通过（1 passed）

### W03：配置与 README 一致性

- **目标**：README 每条命令可复制即用；`.env.example` 与 `Settings` 默认值一致。
- **前置依赖**：W02
- **修改文件**：`README.md`（修改）、`tests/spec/test_dev_spec.py`（修改）
- **实现类/函数**：`tests/spec/test_dev_spec.py::test_env_example_matches_settings()`
- **验收标准**：`python -m pytest tests/spec/test_dev_spec.py -q -k env_example` 通过；README 中每个 ```bash 代码块里的命令均以 `python`/`cd`/`npm`/`curl` 开头（可静态解析）。
- **测试方法**：`python -m pytest tests/spec/test_dev_spec.py -q -k env_example`
- **实测**：`python -m pytest tests/spec -q -k env_example` → 通过（1 passed）

### W04：规格一致性测试

- **目标**：把本文件的承诺变成可机器对账的断言。
- **前置依赖**：W02
- **修改文件**：`tests/spec/test_dev_spec.py`（新增）
- **实现类/函数**：`test_spec_declared_files_exist()`（解析第 7 章目录树并断言文件存在，生成物除外）、`test_task_cards_complete()`（每张卡 6 个字段齐全）、`test_no_placeholders()`（无残留 `<...>`）。
- **验收标准**：`python -m pytest tests/spec/test_dev_spec.py -q` 通过；故意删掉一个树中文件后该测试失败（证明它不是空跑）。
- **测试方法**：`python -m pytest tests/spec/test_dev_spec.py -q`
- **实测**：`python -m pytest tests/spec -q` → 通过（8 passed）

---

## 10. 依赖与版本锁定

| 依赖 | 锁定版本 | 为什么钉这个版本 | 已知不兼容 | 升级前提 |
|---|---|---|---|---|
| Python | 3.14.5 | 本机解释器，无第二个可用版本；代码不使用 3.14 独有语法 | 部分 C 扩展（numpy<2.2、部分 ORM）尚无 3.14 wheel | 引入任何带 C 扩展的包前先确认 wheel 可用 |
| pydantic | 2.13.4 | 本机已装；v2 的 `model_config`/`ConfigDict` 为代码基线 | 与 pydantic v1 语法不兼容，不得混用 `class Config` | 升级需全量回归 `tests/unit/test_schemas.py` |
| fastapi | 0.155.0 | 本机已装；依赖 `StreamingResponse` 做 SSE | 与 starlette 版本强耦合，单独升级会 `ImportError` | 必须与 starlette 同步升级并回归 `test_chat_sse` |
| uvicorn | 0.53.0 | 本机已装；`--reload` 行为稳定 | 与 `anyio` 版本相关；勿混装 uvloop（Windows 不支持） | 升级后验证 W02 启动测试 |
| httpx | 0.28.1 | 本机已装，`TestClient` 依赖；用于 SSE 流读取 | 0.28 起移除 `cert`/`verify` 旧参数；勿写旧签名 | 升级需回归 `test_chat_sse` |
| pytest | 9.1.1 | 本机已装 | 9.x 移除了部分旧插件接口；`pytest-asyncio` 需 1.x | 升级需确认异步用例仍能收集 |
| sqlite3 | 标准库（3.14.5） | 无安装成本；支持 VIEW 与 `mode=ro` URI | Windows 上 `mode=ro` 需 `uri=True`，否则静默失败为可写 | 切换 PostgreSQL 需重写 `app/query/sqlite.py` |
| deepseek-chat | 模型名（服务端版本漂移） | 支持 Function Calling、OpenAI 兼容、成本低 | 不同批次模型输出稳定性不同；不支持 strict mode | 换模型必须重跑 `eval/run.py` 并更新 `eval/baseline.md` |
| Node.js | 25.9.0 | 本机版本；非 LTS，仅本地开发 | 部分原生模块对 25.x 无预编译包 | 生产构建建议降到 22 LTS |
| react | 19.x（以 `package-lock.json` 为准） | 与 Vite 7 模板一致 | 19 移除 `ReactDOM.render` 等旧 API | 升级需回归 `npm run build` |
| echarts | 5.6.x | 中文标签/响应式成熟，`option` 结构稳定 | v6 有 breaking change（主题注册方式） | 升级需重写 `toEChartsOption` |
| vite | 7.x | 与 React 19 模板匹配 | 与 Node 20 以下不兼容 | 升级需验证 `npm run build` |

---

## 11. 测试方案

### 11.1 分层

| 层 | 位置 | 数量（目标） | 覆盖内容 |
|---|---|---|---|
| 单元 | `tests/unit/` | 59 | 规范化/指纹/哈希、Schema 校验、错误码、白名单、策略、证据绑定、上下文裁剪 |
| 集成 | `tests/integration/` | 20 | 真实 SQLite 建库、租户隔离、快照过期、SSE 事件序列 |
| 评测 | `eval/` | 30 + 10（schema 测试 10） | golden set 通过率、坏样本拒绝率 |
| 规格 | `tests/spec/` | 8 | 目录树存在性、任务卡完整性、入口真实性、README 可执行性 |

### 11.2 命令

```bash
python -m pytest -q                                  # 全量（不含需网络的用例）
python -m pytest tests/unit -q                        # 单元
python -m pytest tests/integration -q                 # 集成
python -m pytest tests/spec -q                        # 规格一致性
python eval/run.py --cases eval/cases --out eval/report.json
python eval/run.py --cases eval/cases/bad --expect-reject
```

### 11.3 规格一致性测试（规则 9 落地）

| 文档承诺 | 对账形式 |
|---|---|
| 第 7 章目录树中的文件 | `tests/spec/test_dev_spec.py::test_spec_declared_files_exist` |
| 每张任务卡 6 字段齐全 | `test_task_cards_complete` |
| 「启动入口」真实可用 | `test_entrypoints_are_real`（subprocess + `/health`） |
| `.env.example` 与 `Settings` 一致 | `test_env_example_matches_settings` |
| C7 白名单表 | `tests/unit/test_whitelist.py` 参数化遍历 |
| C6 错误码表 | `tests/unit/test_errors.py` 唯一性与映射断言 |

### 11.4 非功能验收（规则 7）

- **降级**：当 LLM 供应商不可用 / 超时 / 返回非法 JSON 时，系统必须回退到「明示失败」——返回 `E_UPSTREAM_FAILED` 且不输出未经校验的图表，并留下日志字段 `llm_error` 作为可观测证据。
- **回退**：当证据绑定失败时，系统必须只降级该图表块（正文保留），并留下 `binding_failed_reason` 日志。
- **幂等**：`POST /api/chat` 相同 `session_id + message` 连续调用 3 次，不得在服务端产生重复记录（服务端无状态，仅校验不报错）。
- **超时**：单次 LLM 调用超过 30s 抛 `E_UPSTREAM_FAILED`，循环整体不超过 `max_llm_steps` 次。
- **报错可区分**：`E_SNAPSHOT_STALE`（数据过期，可稍后重试）与 `E_ENTITY_NOT_FOUND`（查无此物，需换关键词）必须给出不同文案与不同 HTTP 状态，禁止合并为同一提示。

---

## 12. 假设与待确认项

### 12.1 待确认（每条都阻塞一个决策）

| # | 问题 | 阻塞的决策 | 结论 |
|---|---|---|---|
| Q1 | 数据是自造还是从现有系统导出？ | T02 字段设计、T20 用例期望值 | **已定**：自造（2 租户 / 3 品类 / 12 商品 / 200 订单） |
| Q2 | 是否需要公网演示？ | 鉴权强度（dev header vs JWT）、C5 | **已定**：仅本地演示，`X-Tenant-Id` 即可 |
| Q3 | 是否有 DeepSeek API Key？ | T13 验收方式、T21 评测模式 | **待确认**：默认无 Key，全量测试走 `FakeModel`，`eval` 报告标 `mode=fake` |
| Q4 | 多轮历史是否需要后端持久化？ | T19 存储位置 | **已定**：浏览器 `localStorage`，服务端无状态 |
| Q5 | 前端是否必须中文 UI？ | T17 文案与 C10 | **已定**：中文 UI，且只展示中文动作 |

### 12.2 已登记假设

- A1：单人开发，2 周 × 每天 3–4 小时；超出则按第 3 章「不做」继续砍。
- A2：本阶段不做趋势/同比，只支持跨度 ≤ 90 天的时间窗明细；`E_RANGE_UNSUPPORTED` 是特性而非缺陷。
- A3：`limit` 上限 200 足以覆盖演示数据量；超过则提示缩小范围。
- A4：前端依赖版本以 `package-lock.json` 实际解析结果为准，第 10 章只锁大版本。
- A5：`eval/cases` 的期望值一律由 `oracle_sql` 现算，不手写期望数字（防止用例本身错误）。
- A6：快照刷新由 `db/seed.py` 手动触发，不实现定时任务。

---

## 13. 变更记录

- 2026-11-25 [草案] 首版：确定单域范围、12 条契约、23 张实现任务卡 + 4 张收口任务卡。
- 2026-11-25 [生效] **v0.3** M0–M4 全部交付：27 张任务卡的验收命令实跑通过（91 条测试），结果逐卡回填为 `实测` 行；文档状态由「草案」升「生效」。
- 2026-11-25 [生效] **v0.3** 6.1 的 DDL、6.3 的 `ChartSpec`、6.4 的请求体按实现回写（新增 `category_id` 列、`evidence` 可空、`history` 可选），消除文档与代码的偏差。
- 2026-11-25 [生效] **v0.3** 修复 Tool Loop 的 `tool_call_id` 回填：tool 消息必须回填**模型给的 id**，而不是服务端证据用的 `call_id`（原因：接真实 DeepSeek 时第二次请求返回 400，前端只看到 E_UPSTREAM_FAILED；FakeModel 不校验配对，所以补了 `test_tool_loop_pairing`）。
- 2026-11-25 [生效] **v0.3** `app/config.py` 新增 `load_dotenv()`（无新依赖），`get_settings()` 会先读仓库根 `.env`（原因：原来只认环境变量，`.env.example` 形同摆设，用户填了 Key 也不生效）。
- 2026-11-25 [生效] **v0.3** `create_app()` 在 `web/dist` 存在时挂载静态目录，`uvicorn` 起服务即可直接打开页面（原因：只有 `/health` 与 `/api/chat` 时根路径返回 404，首次使用会以为服务没起来）。
- 2026-11-25 [生效] **v0.3** 补 `[build-system]` 与 `[tool.setuptools.packages.find]`（原因：`pip install -e .` 在扁平布局下报 Multiple top-level packages），并新增 `db/__init__.py`。
- 2026-11-25 [生效] **v0.3** 新增 `eval/gen_cases.py` 到目录树（用例生成改由脚本产出，保证 oracle 可复现）。
- 2026-11-25 [草案] **v0.2** 新增 `tool_result` SSE 事件，并把证据校验拆成「1–3 条前后端各验、第 4 条仅服务端」（原因：前端原先拿不到 `result_hash` 来源，C9 无法实现）。
- 2026-11-25 [草案] **v0.2** 时间语义改为「≤90 天明细放行、只拒趋势/同比」，修正 C6/C12/T10 与 `fetch_orders(date_from,date_to)` 的矛盾。
- 2026-11-25 [草案] **v0.2** T20 用例结构改为 `messages[]`，30 条 = 20 单轮 + 10 双轮（歧义追问）。
- 2026-11-25 [草案] **v0.2** 明确 ChartSpec 以 ```chart 代码块传输（`extract_chart_specs`）；G4 增加「无 Key」口径。
- 2026-11-25 [草案] 业务场景确定为电商商品价格与订单（原因：口径人人都懂，且"日常价/大促价 + 审批 + 生效区间"天然支撑 C4 的当前态语义）。同步新增 `categories` 主数据、`price_versions.price_type`，`v_current_price` 改为按 promo > regular 取唯一行。
- 2026-11-25 [草案] 新增 C12（意图策略与工具可见性同源）与 T22（证据注入坏样本），原因：把"防伪造"从设计描述变成可执行验收。

---

## 14. 自检结果

- 结构：**通过**（14 章齐全且顺序正确；27 张任务卡 6 字段齐全，且每张都附了 `实测` 行；`修改文件` 全部能命中第 7 章目录树）
- 可执行：**通过** —— 27 条验收命令由 W01 逐条实跑，退出码均为 0，结果已回填到各任务卡的 `实测` 行。分层汇总：

  | 层 | 命令 | 实测 |
  |---|---|---|
  | 单元 | `python -m pytest tests/unit -q` | 59 passed（0.49s） |
  | 集成 | `python -m pytest tests/integration -q` | 20 passed（1.19s） |
  | 评测用例 | `python -m pytest tests/eval -q` | 10 passed（0.02s） |
  | 规格一致性 | `python -m pytest tests/spec -q` | 8 passed（0.47s） |
  | 全量 | `python -m pytest -q` | **97 passed**（1.97s） |
  | 评测 | `python eval/run.py --cases eval/cases` | `pass 30/30 rate=1.0 llm_calls=1.73 p95=3ms` |
  | 坏样本 | `python eval/run.py --cases eval/cases/bad --expect-reject` | `rejected 10/10` |
  | 规格 | `python tools/spec_lint.py DEV_SPEC.md` | `RESULT: PASS`（14 章 / 27 卡 / 12 契约） |
  | 前端 | `cd web && npm run build` | `tsc --noEmit` + `vite build` 成功，exit 0 |

- 契约：**通过**（12 条契约均含涉及模块/规则/违反后果/守护测试/变更要求；契约位于任务之前；有独立收口章节；有「不做清单」）
- 非功能：**通过**（降级、回退、幂等、超时、报错可区分均落入 11.4；`test_stale_snapshot_fails_closed`、`test_model_failure_emits_error`、`test_errors_are_distinguishable` 已实跑）
- 防腐：**通过**（12 个依赖钉版本并写明原因；4 条规格一致性测试；文档状态已标注；变更记录存在）
- 待确认项：1 条（Q3 API Key）；其余 4 条已决策，记入 12.1

### 已知偏差

- `app/tools/impl.py::ToolContext` 比原签名多一个 `max_age_hours: int = 24` 字段：快照新鲜度阈值需要从配置传到工具层，而 6.3 未定义该类。其余实现与本章正文一致。
