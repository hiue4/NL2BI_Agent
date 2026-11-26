/**
 * ChatPanel —— 消息列表 + 输入框。
 *
 * 展示约束（C10）：tool_status 的 action 原样显示；tool 名、call_id、
 * 原始 JSON、SQL、trace id 一律不出现在界面上。
 */
import { useEffect, useRef, useState } from "react";
import type { KeyboardEvent, ReactElement } from "react";
import { ChartBlock } from "./ChartBlock";
import type { ChatMessage } from "../types";

interface ChatPanelProps {
  messages: ChatMessage[];
  streaming: boolean;
  onSend: (message: string) => void;
}

const SUGGESTIONS = [
  "华东各品类当前在售均价，柱状图",
  "各区域本月订单金额排名",
  "当前在售商品一共有多少个",
];

function MessageItem({ message }: { message: ChatMessage }): ReactElement {
  if (message.role === "user") {
    return (
      <div className="msg msg-user">
        <div className="avatar avatar-user" aria-hidden="true">
          我
        </div>
        <div className="msg-body">
          <div className="bubble">{message.content}</div>
        </div>
      </div>
    );
  }

  const waiting = message.streaming && message.content === "" && message.charts.length === 0;

  return (
    <div className="msg msg-assistant">
      <div className="avatar avatar-ai" aria-hidden="true">
        AI
      </div>
      <div className="msg-body">
        {message.statuses.length > 0 ? (
          <ul className="status-list" aria-label="查询进度">
            {message.statuses.map((action, index) => (
              <li key={`${message.id}-status-${index}`} className="status-item">
                <span className="status-dot" aria-hidden="true" />
                {action}
              </li>
            ))}
          </ul>
        ) : null}

        {message.content !== "" ? (
          <div className="bubble bubble-assistant">{message.content}</div>
        ) : null}

        {message.charts.map((spec, index) => (
          <ChartBlock
            key={`${message.id}-chart-${spec.evidence.call_id}-${index}`}
            spec={spec}
            results={message.results}
          />
        ))}

        {waiting ? (
          <div className="thinking">
            <span className="thinking-dot" aria-hidden="true" />
            正在生成回答…
          </div>
        ) : null}

        {message.error ? (
          <div className="msg-error" role="alert">
            {message.error.message}
          </div>
        ) : null}
      </div>
    </div>
  );
}

export function ChatPanel({ messages, streaming, onSend }: ChatPanelProps): ReactElement {
  const [draft, setDraft] = useState("");
  const listRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const element = listRef.current;
    if (element) element.scrollTop = element.scrollHeight;
  }, [messages]);

  const submit = (text: string) => {
    const value = text.trim();
    if (value === "" || streaming) return;
    onSend(value);
    setDraft("");
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key !== "Enter" || event.shiftKey) return;
    if (event.nativeEvent.isComposing) return; // 中文输入法候选态不发送
    event.preventDefault();
    submit(draft);
  };

  const canSend = !streaming && draft.trim() !== "";

  return (
    <section className="chat-panel" aria-label="对话区">
      <div className="chat-scroll" ref={listRef}>
        {messages.length === 0 ? (
          <div className="welcome">
            <h2>问一句话，拿到可追溯的数字</h2>
            <p>每个图表都绑定本轮真实查询结果，校验不通过会自动降级为文本。</p>
            <div className="suggestions">
              {SUGGESTIONS.map((item) => (
                <button
                  key={item}
                  type="button"
                  className="suggestion"
                  onClick={() => submit(item)}
                  disabled={streaming}
                >
                  {item}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <>
            {messages.map((message) => (
              <MessageItem key={message.id} message={message} />
            ))}
            <div className="scroll-anchor" aria-hidden="true" />
          </>
        )}
      </div>

      <form
        className="composer"
        onSubmit={(event) => {
          event.preventDefault();
          submit(draft);
        }}
      >
        <textarea
          className="composer-input"
          value={draft}
          rows={2}
          placeholder="问一句，例如：华东各品类当前在售均价，柱状图"
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={handleKeyDown}
          disabled={streaming}
          aria-label="输入问题"
        />
        <button type="submit" className="btn-primary" disabled={!canSend}>
          {streaming ? "生成中…" : "发送"}
        </button>
      </form>
      <p className="composer-hint">Enter 发送 · Shift + Enter 换行 · 只读查询，演示数据</p>
    </section>
  );
}
