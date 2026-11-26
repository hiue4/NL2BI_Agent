/**
 * C9 证据绑定的前端实现（与服务端 app/contracts/evidence.py 判定同源）。
 *
 * 三条件全部满足才允许渲染图表：
 *   1. evidence.call_id 属于本轮收到过的 tool_result；
 *   2. query_fingerprint 与该调用一致；
 *   3. result_hash 与该调用结果一致。
 * 任一不满足 → 只丢弃该图表块，正文与其它图表照常渲染。
 */
import type { ChartSpec, ToolResultMap } from "../types";

export interface VerifyResult {
  ok: boolean;
  reason: string;
}

export function verifyChartSpec(spec: ChartSpec, results: ToolResultMap): VerifyResult {
  const evidence = spec?.evidence;
  if (
    !evidence ||
    typeof evidence.call_id !== "string" ||
    evidence.call_id === "" ||
    typeof evidence.query_fingerprint !== "string" ||
    evidence.query_fingerprint === "" ||
    typeof evidence.result_hash !== "string" ||
    evidence.result_hash === ""
  ) {
    return { ok: false, reason: "图表缺少证据字段" };
  }

  const result = results[evidence.call_id];
  if (!result) {
    return { ok: false, reason: "图表引用的调用不在本轮工具结果中" };
  }

  if (result.query_fingerprint !== evidence.query_fingerprint) {
    return { ok: false, reason: "查询指纹与工具结果不一致" };
  }

  if (result.result_hash !== evidence.result_hash) {
    return { ok: false, reason: "结果哈希与工具结果不一致" };
  }

  return { ok: true, reason: "" };
}
