/**
 * useChat —— POST /api/chat 的 SSE 消费（fetch + ReadableStream 手工解析）。
 *
 * 为什么不用 EventSource：EventSource 只支持 GET，而 /api/chat 必须是带 body 与
 * X-Tenant-Id 头的 POST，所以这里自己解析 text/event-stream。
 *
 * 解析器必须能处理：
 *   - 一个 chunk 里包含多个事件；
 *   - 一条事件被切成多个 chunk（半条事件）；
 *   - 多字节 UTF-8 被切在字节中间（由 TextDecoder({stream:true}) 兜住）；
 *   - \r\n / \n / \r 三种换行，以及 \r\n 恰好被切成 "\r" + "\n"。
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  DEFAULT_TENANT,
  STORAGE_KEY,
  isTenantId,
  type ChartRow,
  type ChartSpec,
  type ChartType,
  type ChatError,
  type ChatMessage,
  type StoredChatState,
  type TenantId,
  type ToolResultInfo,
  type ToolResultMap,
} from "./types";

/* ------------------------------------------------------------------ */
/* 基础工具                                                            */
/* ------------------------------------------------------------------ */

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function asString(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function asNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function asBoolean(value: unknown): boolean | null {
  return typeof value === "boolean" ? value : null;
}

function createId(prefix: string): string {
  return `${prefix}_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;
}

/* ------------------------------------------------------------------ */
/* SSE                                                                 */
/* ------------------------------------------------------------------ */

export interface SSEEvent {
  event: string;
  /** 单行 JSON 解析后的对象；解析失败时以 error 事件形式下发。 */
  data: Record<string, unknown>;
}

const CHART_TYPES: readonly ChartType[] = ["bar", "line", "pie", "table"];

function parseChartRows(value: unknown): ChartRow[] | null {
  if (!Array.isArray(value)) return null;
  const rows: ChartRow[] = [];
  for (const item of value) {
    if (!isRecord(item)) continue;
    const label = asString(item.label);
    const num = asNumber(item.value);
    if (label === null || num === null) continue;
    rows.push({ label, value: num });
  }
  return rows;
}

function parseChartEvidence(value: unknown): ChartSpec["evidence"] | null {
  if (!isRecord(value)) return null;
  const callId = asString(value.call_id);
  const fingerprint = asString(value.query_fingerprint);
  const hash = asString(value.result_hash);
  if (!callId || !fingerprint || !hash) return null;
  return { call_id: callId, query_fingerprint: fingerprint, result_hash: hash };
}

/** 防御式解析：ChartSpec 结构不对就整块丢弃，绝不半渲染。 */
export function parseChartSpec(value: unknown): ChartSpec | null {
  if (!isRecord(value)) return null;
  const chartType = CHART_TYPES.find((item) => item === value.chart_type);
  if (!chartType) return null;
  const rows = parseChartRows(value.rows);
  const evidence = parseChartEvidence(value.evidence);
  if (rows === null || evidence === null) return null;
  const precision = asNumber(value.precision);
  return {
    chart_type: chartType,
    title: asString(value.title) ?? "",
    dimension: asString(value.dimension) ?? "",
    metric: asString(value.metric) ?? "",
    unit: asString(value.unit) ?? "",
    precision: precision === null ? 2 : Math.min(4, Math.max(0, Math.trunc(precision))),
    rows,
    evidence,
  };
}

function parseToolResult(value: unknown): ToolResultInfo | null {
  if (!isRecord(value)) return null;
  const callId = asString(value.call_id);
  const fingerprint = asString(value.query_fingerprint);
  const hash = asString(value.result_hash);
  if (!callId || !fingerprint || !hash) return null;
  return {
    call_id: callId,
    tool: asString(value.tool) ?? "",
    query_fingerprint: fingerprint,
    result_hash: hash,
    row_count: asNumber(value.row_count) ?? 0,
    complete: asBoolean(value.complete) ?? false,
  };
}

/**
 * 增量 SSE 解析器：喂 chunk 文本，吐出已完整的事件。
 * 行分隔符按 SSE 规范接受 \r\n、\n、\r 三种。
 */
export class SSEParser {
  private buffer = "";
  private eventName = "";
  private dataLines: string[] = [];

  push(chunk: string): SSEEvent[] {
    this.buffer += chunk;
    const events: SSEEvent[] = [];
    for (;;) {
      const newline = /[\r\n]/.exec(this.buffer);
      if (newline === null) break;
      const index = newline.index;
      const char = this.buffer.charAt(index);
      // chunk 恰好断在 "\r" 上：可能是被切开的 "\r\n"，等下一个 chunk 再判。
      if (char === "\r" && index === this.buffer.length - 1) break;
      const width = char === "\r" && this.buffer.charAt(index + 1) === "\n" ? 2 : 1;
      const line = this.buffer.slice(0, index);
      this.buffer = this.buffer.slice(index + width);
      const event = this.consumeLine(line);
      if (event) events.push(event);
    }
    return events;
  }

  /** 流结束时调用：处理没有以空行收尾的最后一条事件。 */
  flush(): SSEEvent[] {
    const events: SSEEvent[] = [];
    const rest = this.buffer.replace(/\r$/, "");
    this.buffer = "";
    if (rest.length > 0) {
      const event = this.consumeLine(rest);
      if (event) events.push(event);
    }
    const last = this.dispatch();
    if (last) events.push(last);
    return events;
  }

  private consumeLine(line: string): SSEEvent | null {
    if (line === "") return this.dispatch();
    if (line.startsWith(":")) return null; // 注释 / 心跳
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") {
      this.eventName = value.trim();
    } else if (field === "data") {
      this.dataLines.push(value);
    }
    return null;
  }

  private dispatch(): SSEEvent | null {
    const name = this.eventName;
    const lines = this.dataLines;
    this.eventName = "";
    this.dataLines = [];
    if (name === "" && lines.length === 0) return null;
    const raw = lines.join("\n");
    if (raw.trim() === "") return null;

    let parsed: unknown;
    try {
      parsed = JSON.parse(raw);
    } catch {
      return {
        event: "error",
        data: { code: "E_BAD_EVENT", message: "无法解析服务端返回的数据" },
      };
    }
    if (!isRecord(parsed)) {
      return {
        event: "error",
        data: { code: "E_BAD_EVENT", message: "无法解析服务端返回的数据" },
      };
    }
    return { event: name === "" ? "message" : name, data: parsed };
  }
}

/** 便捷函数：一次性解析一段完整文本（用于调试 / 复用）。 */
export function parseSSE(chunk: string): SSEEvent[] {
  const parser = new SSEParser();
  return [...parser.push(chunk), ...parser.flush()];
}

/* ------------------------------------------------------------------ */
/* localStorage 持久化                                                 */
/* ------------------------------------------------------------------ */

function readStoredMessage(value: unknown): ChatMessage | null {
  if (!isRecord(value)) return null;
  const role = value.role === "user" || value.role === "assistant" ? value.role : null;
  if (role === null) return null;

  const statuses = Array.isArray(value.statuses)
    ? value.statuses.filter((item): item is string => typeof item === "string")
    : [];

  const charts = Array.isArray(value.charts)
    ? value.charts.map(parseChartSpec).filter((item): item is ChartSpec => item !== null)
    : [];

  const results: ToolResultMap = {};
  if (isRecord(value.results)) {
    for (const key of Object.keys(value.results)) {
      const info = parseToolResult(value.results[key]);
      if (info) results[info.call_id] = info;
    }
  }

  let error: ChatError | null = null;
  if (isRecord(value.error)) {
    const message = asString(value.error.message);
    if (message) {
      error = { code: asString(value.error.code) ?? "E_UPSTREAM_FAILED", message };
    }
  }

  return {
    id: asString(value.id) ?? createId(role === "user" ? "u" : "a"),
    role,
    content: asString(value.content) ?? "",
    statuses,
    charts,
    results,
    error,
    // 刷新后不恢复“流式中”状态，避免出现永远转圈的消息。
    streaming: false,
  };
}

function loadStoredState(): StoredChatState | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    if (!isRecord(parsed)) return null;
    const tenantId = isTenantId(parsed.tenantId) ? parsed.tenantId : DEFAULT_TENANT;
    const messages = Array.isArray(parsed.messages)
      ? parsed.messages
          .map(readStoredMessage)
          .filter((item): item is ChatMessage => item !== null)
      : [];
    return { tenantId, messages };
  } catch {
    return null;
  }
}

function saveStoredState(state: StoredChatState): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {
    /* 存储不可用（隐私模式 / 配额满）时静默降级，不影响对话。 */
  }
}

/* ------------------------------------------------------------------ */
/* Hook                                                               */
/* ------------------------------------------------------------------ */

export interface UseChatResult {
  messages: ChatMessage[];
  streaming: boolean;
  tenantId: TenantId;
  setTenantId: (tenantId: TenantId) => void;
  send: (message: string) => Promise<void>;
  clear: () => void;
}

const NETWORK_ERROR: ChatError = {
  code: "E_NETWORK",
  message: "无法连接服务，请确认后端已启动后重试",
};

const FALLBACK_ERROR: ChatError = {
  code: "E_UPSTREAM_FAILED",
  message: "服务暂时不可用，请稍后再试",
};

async function readHttpError(response: Response): Promise<ChatError> {
  try {
    const text = await response.text();
    if (text) {
      const parsed: unknown = JSON.parse(text);
      if (isRecord(parsed)) {
        const message = asString(parsed.message) ?? asString(parsed.detail);
        const code = asString(parsed.code) ?? `E_HTTP_${response.status}`;
        if (message) return { code, message };
      }
    }
  } catch {
    /* 非 JSON 响应体，走兜底文案 */
  }
  return { ...FALLBACK_ERROR, code: `E_HTTP_${response.status}` };
}

export function useChat(baseUrl: string): UseChatResult {
  const restored = useMemo(loadStoredState, []);
  const [messages, setMessages] = useState<ChatMessage[]>(restored?.messages ?? []);
  const [tenantId, setTenantIdState] = useState<TenantId>(restored?.tenantId ?? DEFAULT_TENANT);
  const [streaming, setStreaming] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const busyRef = useRef(false);
  const sessionRef = useRef<string>(createId("s"));

  // 流式过程中不写盘：避免每个 token 都写一次 localStorage；
  // 流结束（streaming=false）时一次性落盘。
  useEffect(() => {
    if (streaming) return;
    saveStoredState({ tenantId, messages });
  }, [tenantId, messages, streaming]);

  const clear = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    busyRef.current = false;
    setStreaming(false);
    setMessages([]);
    sessionRef.current = createId("s");
  }, []);

  const setTenantId = useCallback((next: TenantId) => {
    // 不同租户的数据不能混在同一段对话里，切换即开新会话。
    abortRef.current?.abort();
    abortRef.current = null;
    busyRef.current = false;
    setStreaming(false);
    setTenantIdState(next);
    setMessages([]);
    sessionRef.current = createId("s");
  }, []);

  const send = useCallback(
    async (raw: string) => {
      const text = raw.trim();
      if (text === "" || busyRef.current) return;

      busyRef.current = true;
      setStreaming(true);

      const userMessage: ChatMessage = {
        id: createId("u"),
        role: "user",
        content: text,
        statuses: [],
        charts: [],
        results: {},
        error: null,
        streaming: false,
      };
      const assistantId = createId("a");
      const assistantMessage: ChatMessage = {
        id: assistantId,
        role: "assistant",
        content: "",
        statuses: [],
        charts: [],
        results: {},
        error: null,
        streaming: true,
      };
      setMessages((prev) => [...prev, userMessage, assistantMessage]);

      const patch = (updater: (message: ChatMessage) => ChatMessage) => {
        setMessages((prev) => prev.map((item) => (item.id === assistantId ? updater(item) : item)));
      };

      const controller = new AbortController();
      abortRef.current = controller;

      try {
        const response = await fetch(`${baseUrl}/api/chat`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "text/event-stream",
            "X-Tenant-Id": tenantId,
          },
          body: JSON.stringify({ session_id: sessionRef.current, message: text }),
          signal: controller.signal,
        });

        if (!response.ok) {
          const failure = await readHttpError(response);
          patch((message) => ({ ...message, error: failure }));
          return;
        }
        if (!response.body) {
          patch((message) => ({ ...message, error: FALLBACK_ERROR }));
          return;
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder("utf-8");
        const parser = new SSEParser();
        let terminal = false;

        const consume = (events: SSEEvent[]) => {
          for (const event of events) {
            if (terminal) return;
            switch (event.event) {
              case "meta": {
                // session_id / turn_id 仅用于内部串联，不展示给用户。
                break;
              }
              case "tool_status": {
                const action = asString(event.data.action);
                if (action) {
                  patch((message) =>
                    message.statuses[message.statuses.length - 1] === action
                      ? message
                      : { ...message, statuses: [...message.statuses, action] },
                  );
                }
                break;
              }
              case "tool_result": {
                const info = parseToolResult(event.data);
                if (info) {
                  patch((message) => ({
                    ...message,
                    results: { ...message.results, [info.call_id]: info },
                  }));
                }
                break;
              }
              case "text_delta": {
                const delta = asString(event.data.text);
                if (delta) {
                  patch((message) => ({ ...message, content: message.content + delta }));
                }
                break;
              }
              case "chart": {
                const spec = parseChartSpec(event.data);
                if (spec) {
                  patch((message) => ({ ...message, charts: [...message.charts, spec] }));
                }
                break;
              }
              case "final": {
                // 定稿：整体替换流式草稿，绝不拼接。
                const content = asString(event.data.content);
                if (content !== null) {
                  patch((message) => ({ ...message, content }));
                }
                break;
              }
              case "error": {
                const code = asString(event.data.code) ?? FALLBACK_ERROR.code;
                const message = asString(event.data.message) ?? FALLBACK_ERROR.message;
                patch((item) => ({ ...item, error: { code, message } }));
                terminal = true;
                break;
              }
              case "done": {
                terminal = true;
                break;
              }
              default:
                break;
            }
          }
        };

        while (!terminal) {
          const { done, value } = await reader.read();
          if (done) {
            // 冲掉解码器里残留的半个多字节字符与解析器里没写完的事件。
            consume(parser.push(decoder.decode()));
            consume(parser.flush());
            break;
          }
          consume(parser.push(decoder.decode(value, { stream: true })));
        }

        if (terminal) {
          // done / error 一定是最后一个事件，可以立刻释放连接。
          await reader.cancel().catch(() => undefined);
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          const failure =
            error instanceof Error && error.name === "AbortError" ? FALLBACK_ERROR : NETWORK_ERROR;
          patch((message) => ({ ...message, error: failure }));
        }
      } finally {
        // 只有"当前这一轮"才允许复位忙碌状态：清空 / 切换租户时旧请求的
        // finally 不能把新一轮的 streaming 状态冲掉。
        if (abortRef.current === controller) {
          abortRef.current = null;
          busyRef.current = false;
          setStreaming(false);
        }
        patch((message) => (message.streaming ? { ...message, streaming: false } : message));
      }
    },
    [baseUrl, tenantId],
  );

  return { messages, streaming, tenantId, setTenantId, send, clear };
}
