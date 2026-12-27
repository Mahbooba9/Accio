import { FormEvent, useRef, useState } from "react";
import { ArrowUp, Bot, ChevronDown, ChevronUp, Sparkles, Wrench } from "lucide-react";
import { AgentMessage, ToolCall, api } from "../api";

type Props = {
  token: string;
  onCartChanged: () => void;
};

export default function ChatPanel({ token, onCartChanged }: Props) {
  const [messages, setMessages] = useState<AgentMessage[]>([]);
  const [traces, setTraces] = useState<Record<number, ToolCall[]>>({});
  const [toolHistory, setToolHistory] = useState<ToolCall[]>([]);
  const [expanded, setExpanded] = useState<number | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const inputRef = useRef<HTMLTextAreaElement>(null);

  async function send(event?: FormEvent) {
    event?.preventDefault();
    const message = text.trim();
    if (!message || busy) return;
    setText("");
    setError("");
    setBusy(true);
    const history = messages;
    setMessages((old) => [...old, { role: "user", content: message }]);
    try {
      const result = await api.chat(token, message, history.slice(-16), toolHistory.slice(-12));
      setMessages((old) => [...old, { role: "assistant", content: result.reply }]);
      setTraces((old) => ({ ...old, [history.length + 1]: result.tool_calls }));
      setToolHistory((old) => [...old, ...result.tool_calls].slice(-12));
      onCartChanged();
      inputRef.current?.focus();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Genie could not respond.");
      setMessages((old) => [...old, { role: "assistant", content: "I couldn't complete that request. Please check the error and try again." }]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel chat-panel">
      <header className="panel-heading chat-heading">
        <div className="genie-avatar"><Sparkles size={18} /></div>
        <div><h2>Talk to Genie</h2><p>Your thoughtful food companion</p></div>
        <span className="live-indicator"><i /> ready</span>
      </header>
      <div className="chat-messages">
        {messages.length === 0 && (
          <div className="welcome-message">
            <div className="welcome-sparkle"><Sparkles size={25} /></div>
            <span className="eyebrow">YOUR TABLE, YOUR RULES</span>
            <h3>What sounds good today?</h3>
            <p>Tell me what you're craving. I'll find something that fits your taste and preferences.</p>
            <div className="prompt-suggestions">
              {["Something spicy under ₹300", "A Jain-friendly lunch", "No peanuts, please"].map((item) => (
                <button key={item} type="button" onClick={() => { setText(item); inputRef.current?.focus(); }}>{item}<span>↗</span></button>
              ))}
            </div>
          </div>
        )}
        {messages.map((message, index) => (
          <div className={`message-row ${message.role}`} key={`${index}-${message.content.slice(0, 10)}`}>
            {message.role === "assistant" && <div className="small-avatar"><Bot size={15} /></div>}
            <div className="message-content">
              <div className="message-bubble">{message.content}</div>
              {traces[index] && traces[index].length > 0 && (
                <div className="tool-trace">
                  <button type="button" className="trace-toggle" onClick={() => setExpanded(expanded === index ? null : index)}>
                    <Wrench size={13} /> {traces[index].length} tool {traces[index].length === 1 ? "call" : "calls"}
                    {expanded === index ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                  </button>
                  {expanded === index && <div className="trace-list">{traces[index].map((call, n) => (
                    <details key={`${call.name}-${n}`} open>
                      <summary><span className={call.error ? "trace-failed" : "trace-ok"}>{call.error ? "!" : "✓"}</span>{call.name}</summary>
                      <pre>{call.error || JSON.stringify(call.result, null, 2)}</pre>
                    </details>
                  ))}</div>}
                </div>
              )}
            </div>
          </div>
        ))}
        {busy && <div className="typing-indicator"><span /><span /><span /> Genie is thinking</div>}
        {error && <div className="inline-error">{error}</div>}
      </div>
      <form className="chat-composer" onSubmit={send}>
        <textarea
          ref={inputRef}
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void send(); } }}
          placeholder="Tell Genie what you're craving..."
          rows={1}
          maxLength={6000}
          aria-label="Message Genie"
        />
        <button className="send-button" type="submit" disabled={!text.trim() || busy} aria-label="Send message"><ArrowUp size={18} /></button>
        <small>Genie always shows your order before placing it.</small>
      </form>
    </section>
  );
}
