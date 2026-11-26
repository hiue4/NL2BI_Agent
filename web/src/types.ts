/**
 * 前端共享类型（与 DEV_SPEC 6.3 / 6.4 / C10 保持一致）。
 *
 * 重要：前端只接受 ChartSpec，绝不接受模型输出的 ECharts option。
 */

/** 演示用租户。注意第二个租户 id 是 t_globex（不是 t_globox）。 */
export type TenantId = "t_acme" | "t_globex";

export interface TenantOption {
  id: TenantId;
  label: string;
}

export const TENANTS: readonly TenantOption[] = [
  { id: "t_acme", label: "租户 A" },
  { id: "t_globex", label: "租户 B" },
];

export const DEFAULT_TENANT: TenantId = "t_acme";

export type ChartType = "bar" | "line" | "pie" | "table";

export interface ChartEvidence {
  call_id: string;
  query_fingerprint: string;
  result_hash: string;
}

export interface ChartRow {
  label: string;
  value: number;
}

export interface ChartSpec {
  chart_type: ChartType;
  title: string;
  dimension: string;
  metric: string;
  unit: string;
  /** 0..4 */
  precision: number;
  rows: ChartRow[];
  evidence: ChartEvidence;
}

/** 本轮收到过的 tool_result，按 call_id 索引，用于前端证据校验。 */
export interface ToolResultInfo {
  call_id: string;
  tool: string;
  query_fingerprint: string;
  result_hash: string;
  row_count: number;
  complete: boolean;
}

export type ToolResultMap = Record<string, ToolResultInfo>;

/** 面向用户只展示 message（中文文案），code 仅用于内部排查。 */
export interface ChatError {
  code: string;
  message: string;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  /** final 事件会整体替换该字段，不是拼接。 */
  content: string;
  /** 只存中文动作，绝不存工具名 / call_id / 原始 JSON。 */
  statuses: string[];
  charts: ChartSpec[];
  results: ToolResultMap;
  error: ChatError | null;
  streaming: boolean;
}

export interface StoredChatState {
  tenantId: TenantId;
  messages: ChatMessage[];
}

export const STORAGE_KEY = "nl2bi.chat.v1";

/** C10：工具名 → 中文动作。前端任何情况下都不展示左边的工具名。 */
export const TOOL_DISPLAY: Record<string, string> = {
  resolve_entity: "正在核对业务对象",
  query_current_price: "正在查询当前售价",
  query_orders: "正在查询订单",
  analyze_current_data: "正在分析当前数据",
};

export function isTenantId(value: unknown): value is TenantId {
  return value === "t_acme" || value === "t_globex";
}
