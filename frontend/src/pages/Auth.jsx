import { useState } from "react";
import { useApp } from "../App.jsx";
import { authLogin, authRegister } from "../api/client";

// Pre-login gate: a branded login / register card. On success it hands the token up to App.
export default function Auth({ onAuthed }) {
  const { t, lang, setLang } = useApp();
  const [mode, setMode] = useState("login"); // login | register
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const [notice, setNotice] = useState(null);

  async function submit(e) {
    e.preventDefault();
    setErr(null);
    setNotice(null);
    setBusy(true);
    try {
      if (mode === "register") {
        // Register only creates the account; the user then logs in explicitly.
        await authRegister(username.trim(), password);
        setMode("login");
        setPassword("");
        setNotice(t.authRegistered);
        setBusy(false);
      } else {
        const res = await authLogin(username.trim(), password);
        onAuthed(res.token, res.username);
      }
    } catch (e) {
      setErr(e.message);
      setBusy(false);
    }
  }

  function switchMode(m) {
    setMode(m);
    setErr(null);
    setNotice(null);
  }

  return (
    <div className="auth-wrap">
      <div className="auth-card">
        <div className="auth-brand">
          <span className="auth-mark">🪔</span>
          <h1>{t.appTitle}</h1>
          <div className="auth-tag">{t.tagline}</div>
        </div>

        <div className="tabs auth-tabs">
          <button className={mode === "login" ? "active" : ""} onClick={() => switchMode("login")}>
            {t.authLogin}
          </button>
          <button className={mode === "register" ? "active" : ""} onClick={() => switchMode("register")}>
            {t.authRegister}
          </button>
        </div>

        {notice && <div className="auth-notice">{notice}</div>}

        <form onSubmit={submit}>
          <label className="label">{t.authUsername}</label>
          <input
            className="input" value={username} onChange={(e) => setUsername(e.target.value)}
            autoComplete="username" minLength={3} required
          />
          <label className="label">{t.authPassword}</label>
          <input
            className="input" type="password" value={password} onChange={(e) => setPassword(e.target.value)}
            autoComplete={mode === "login" ? "current-password" : "new-password"} minLength={6} required
          />
          {err && <div className="error">{err}</div>}
          <button className="btn" type="submit" disabled={busy || !username.trim() || !password}>
            {busy ? "..." : mode === "login" ? t.authLogin : t.authRegister}
          </button>
        </form>

        <div className="auth-switch">
          {mode === "login" ? t.authNoAccount : t.authHaveAccount}{" "}
          <button className="auth-link" onClick={() => switchMode(mode === "login" ? "register" : "login")}>
            {mode === "login" ? t.authRegister : t.authLogin}
          </button>
        </div>

        <div className="lang-toggle auth-lang">
          <button className={lang === "en" ? "active" : ""} onClick={() => setLang("en")}>EN</button>
          <button className={lang === "hi" ? "active" : ""} onClick={() => setLang("hi")}>हिं</button>
        </div>
      </div>
    </div>
  );
}
