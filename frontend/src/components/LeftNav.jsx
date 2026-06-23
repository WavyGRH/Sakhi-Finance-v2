import { useState } from "react";
import { NavLink } from "react-router-dom";
import { useApp } from "../App.jsx";
import { speak, getVoiceEngine, setVoiceEngine } from "../voice";

const LINKS = [
  { to: "/", key: "navHome", icon: "🏠", end: true },
  { to: "/talk", key: "talkCta", icon: "🎤" },
  { to: "/applicant", key: "navApply", icon: "📝" },
  { to: "/admin", key: "navAdmin", icon: "📊" },
];

// Persistent navigation rail on desktop; slide-in drawer on mobile (controlled by `open`).
export default function LeftNav({ open, onClose }) {
  const { t, lang, setLang, easyMode, setEasyMode, user, logout } = useApp();
  const [engine, setEngine] = useState(getVoiceEngine());
  const chooseEngine = (e) => { setEngine(e); setVoiceEngine(e); };
  const testVoice = () => speak((t.voice && t.voice.home) || t.tagline, lang);
  return (
    <>
      {open && <div className="nav-overlay" onClick={onClose} />}
      <nav className={"left-nav" + (open ? " open" : "")}>
        <div className="left-nav-brand">
          <span className="ln-mark">🪔</span>
          <div>
            <div className="ln-title">{t.appTitle}</div>
            <div className="ln-tag">{t.tagline}</div>
          </div>
        </div>

        <div className="left-nav-links">
          {LINKS.map((l) => (
            <NavLink
              key={l.to}
              to={l.to}
              end={l.end}
              onClick={onClose}
              className={({ isActive }) => "ln-link" + (isActive ? " active" : "")}
            >
              <span className="ln-icon">{l.icon}</span>
              {t[l.key]}
            </NavLink>
          ))}
        </div>

        <div className="left-nav-controls">
          <div className="lang-toggle ln-lang">
            <button className={lang === "en" ? "active" : ""} onClick={() => setLang("en")}>EN</button>
            <button className={lang === "hi" ? "active" : ""} onClick={() => setLang("hi")}>हिं</button>
          </div>
          <button
            className={"easy-toggle ln-easy" + (easyMode ? " active" : "")}
            onClick={() => setEasyMode(!easyMode)}
            aria-pressed={easyMode}
          >
            🔊 {t.easyMode}
          </button>

          <div className="ln-voice">
            <div className="ln-voice-h">{t.voiceEngine}</div>
            <div className="lang-toggle ln-lang">
              <button className={engine === "auto" ? "active" : ""} onClick={() => chooseEngine("auto")}>{t.voiceAuto}</button>
              <button className={engine === "browser" ? "active" : ""} onClick={() => chooseEngine("browser")}>{t.voiceBrowser}</button>
              <button className={engine === "server" ? "active" : ""} onClick={() => chooseEngine("server")}>{t.voiceNatural}</button>
            </div>
            <button className="ln-test" onClick={testVoice}>🔊 {t.voiceTest}</button>
          </div>

          <div className="ln-account">
            {user && <span className="ln-user">👤 {user}</span>}
            <button className="ln-logout" onClick={logout}>{t.authLogout}</button>
          </div>
        </div>
      </nav>
    </>
  );
}
