import { useState } from "react";
import { useApp } from "../App.jsx";
import { explain } from "../api/client";
import { speak } from "../voice";

export default function AskSakhi({ applicationId }) {
  const { t, lang, easyMode } = useApp();
  const [msgs, setMsgs] = useState([]); // {role: 'user'|'assistant', content}
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);

  async function send(q) {
    const question = (q ?? input).trim();
    if (!question || busy) return;
    setErr(null);
    setBusy(true);
    const history = msgs.map((m) => ({ role: m.role, content: m.content }));
    setMsgs((m) => [...m, { role: "user", content: question }]);
    setInput("");
    try {
      const r = await explain({ application_id: applicationId, question, history, language: lang });
      setMsgs((m) => [...m, { role: "assistant", content: r.reply }]);
      if (easyMode) speak(r.reply, lang);
    } catch (e) {
      setErr(t.askError);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card ask-sakhi">
      <h2>🤖 {t.askTitle}</h2>

      <div className="chips">
        {t.askChips.map((c, i) => (
          <button key={i} className="chip" onClick={() => send(c)} disabled={busy}>
            {c}
          </button>
        ))}
      </div>

      {msgs.length > 0 && (
        <div className="chat">
          {msgs.map((m, i) => (
            <div key={i} className={"bubble " + m.role}>
              <span>{m.content}</span>
              {m.role === "assistant" && (
                <button className="speak-btn" onClick={() => speak(m.content, lang)} aria-label={t.replay}>
                  🔊
                </button>
              )}
            </div>
          ))}
          {busy && <div className="bubble assistant muted">…</div>}
        </div>
      )}

      {err && <div className="error">{err}</div>}

      <div className="ask-input">
        <input
          className="input"
          value={input}
          placeholder={t.askPlaceholder}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && send()}
          style={{ marginBottom: 0 }}
        />
        <button className="btn" onClick={() => send()} disabled={busy || !input.trim()}>
          {t.askSend}
        </button>
      </div>
    </div>
  );
}
