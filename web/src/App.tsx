import { useEffect, useState } from "react";
import { ChatPanel } from "./components/ChatPanel";
import { useChat } from "./useChat";
import { TENANTS, type TenantId } from "./types";
import type { ReactElement } from "react";

/**
 * 开发期与生产期都只请求同源地址：Vite dev server 用 proxy 转发 /api 与 /health
 * 到 http://127.0.0.1:8000；构建产物由后端同源托管时同样可用。
 */
const API_BASE = "";

type HealthState = "checking" | "ok" | "down";

const HEALTH_TEXT: Record<HealthState, string> = {
  checking: "正在检测服务",
  ok: "服务已连接",
  down: "服务未连接",
};

export default function App(): ReactElement {
  const { messages, streaming, tenantId, setTenantId, send, clear } = useChat(API_BASE);
  const [health, setHealth] = useState<HealthState>("checking");

  useEffect(() => {
    const controller = new AbortController();
    fetch(`${API_BASE}/health`, { signal: controller.signal })
      .then((response) => {
        setHealth(response.ok ? "ok" : "down");
      })
      .catch(() => {
        if (!controller.signal.aborted) setHealth("down");
      });
    return () => controller.abort();
  }, []);

  return (
    <div className="app">
      <header className="app-header">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            NL
          </span>
          <div className="brand-text">
            <h1>NL2BI 智能问数</h1>
            <p>商品价格与订单 · 受治理的只读查询</p>
          </div>
        </div>

        <div className="header-actions">
          <span className={`health health-${health}`} title={HEALTH_TEXT[health]}>
            <i className="health-dot" aria-hidden="true" />
            {HEALTH_TEXT[health]}
          </span>

          <label className="tenant-select">
            <span>租户</span>
            <select
              value={tenantId}
              onChange={(event) => setTenantId(event.target.value as TenantId)}
              disabled={streaming}
              aria-label="切换租户"
            >
              {TENANTS.map((tenant) => (
                <option key={tenant.id} value={tenant.id}>
                  {tenant.label}
                </option>
              ))}
            </select>
          </label>

          <button
            type="button"
            className="btn-ghost"
            onClick={clear}
            disabled={streaming || messages.length === 0}
          >
            清空
          </button>
        </div>
      </header>

      <ChatPanel messages={messages} streaming={streaming} onSend={send} />

      <footer className="app-footer">
        <span>演示环境 · 数据仅来自当前快照</span>
        <span className="footer-sep" aria-hidden="true">
          /
        </span>
        <span>图表数值均绑定本轮工具调用</span>
      </footer>
    </div>
  );
}
