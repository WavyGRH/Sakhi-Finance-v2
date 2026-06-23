import { useState, useEffect, createContext, useContext } from "react";
import { Routes, Route, Link, useLocation } from "react-router-dom";
import { STR } from "./i18n/strings";
import { speak, cancelSpeech } from "./voice";
import { authMe } from "./api/client";
import LeftNav from "./components/LeftNav.jsx";
import ContextPanel from "./components/ContextPanel.jsx";
import Auth from "./pages/Auth.jsx";
import Home from "./pages/Home.jsx";
import Talk from "./pages/Talk.jsx";
import Applicant from "./pages/Applicant.jsx";
import UpiUpload from "./pages/UpiUpload.jsx";
import Psychometric from "./pages/Psychometric.jsx";
import Result from "./pages/Result.jsx";
import Admin from "./pages/Admin.jsx";

export const AppCtx = createContext(null);

const SCRIPT_KEYS = {
  "/": "home",
  "/applicant": "applicant",
  "/upi": "upi",
  "/test": "test",
  "/result": "result",
};

export default function App() {
  const [lang, setLang] = useState("en");
  const [navOpen, setNavOpen] = useState(false);
  const [token, setToken] = useState(() => { try { return localStorage.getItem("sakhi.token"); } catch { return null; } });
  const [user, setUser] = useState(() => { try { return localStorage.getItem("sakhi.user"); } catch { return null; } });
  const [easyMode, setEasyModeState] = useState(() => {
    try { return localStorage.getItem("sakhi.easyMode") === "1"; } catch { return false; }
  });
  const [flow, setFlow] = useState({
    name: "", age: 30, dependents: 1, upiFeatures: null, psychResponses: [], result: null,
  });

  const t = STR[lang];

  const setEasyMode = (v) => {
    setEasyModeState(v);
    try { localStorage.setItem("sakhi.easyMode", v ? "1" : "0"); } catch { /* ignore */ }
  };

  function onAuthed(tok, username) {
    try { localStorage.setItem("sakhi.token", tok); localStorage.setItem("sakhi.user", username); } catch { /* ignore */ }
    setToken(tok);
    setUser(username);
  }
  function logout() {
    try { localStorage.removeItem("sakhi.token"); localStorage.removeItem("sakhi.user"); } catch { /* ignore */ }
    setToken(null);
    setUser(null);
  }

  // Validate a stored token once on load; drop it if expired/invalid.
  useEffect(() => {
    if (token) authMe(token).catch(() => logout());
  }, []); // eslint-disable-line

  const { pathname } = useLocation();
  const scriptKey = SCRIPT_KEYS[pathname];
  const script = scriptKey ? t.voice[scriptKey] : null;

  useEffect(() => {
    if (token && easyMode && script) speak(script, lang);
    return () => cancelSpeech();
  }, [token, easyMode, script, lang]);

  useEffect(() => { setNavOpen(false); }, [pathname]);

  return (
    <AppCtx.Provider value={{ lang, setLang, flow, setFlow, t, easyMode, setEasyMode, user, logout }}>
      {!token ? (
        <Auth onAuthed={onAuthed} />
      ) : (
        <div className="demo-shell">
          <LeftNav open={navOpen} onClose={() => setNavOpen(false)} />

          <div className={"app-shell" + (easyMode ? " easy-mode" : "")}>
            <header className="topbar">
              <div className="topbar-left">
                <button className="nav-burger" onClick={() => setNavOpen(true)} aria-label="Menu">☰</button>
                <div>
                  <h1>
                    <Link to="/" style={{ color: "white", textDecoration: "none" }}>{t.appTitle}</Link>
                  </h1>
                  <div className="tagline">{t.tagline}</div>
                </div>
              </div>
              <div className="topbar-controls">
                <button
                  className={"easy-toggle" + (easyMode ? " active" : "")}
                  onClick={() => setEasyMode(!easyMode)}
                  aria-pressed={easyMode}
                  title={t.easyMode}
                >
                  🔊 {t.easyMode}
                </button>
                <div className="lang-toggle">
                  <button className={lang === "en" ? "active" : ""} onClick={() => setLang("en")}>EN</button>
                  <button className={lang === "hi" ? "active" : ""} onClick={() => setLang("hi")}>हिं</button>
                </div>
              </div>
            </header>

            {easyMode && script && (
              <div className="voice-caption">
                <span className="voice-caption-text">{script}</span>
                <button className="voice-replay" onClick={() => speak(script, lang)} aria-label={t.replay} title={t.replay}>
                  🔊
                </button>
              </div>
            )}

            <main className="content">
              <Routes>
                <Route path="/" element={<Home />} />
                <Route path="/talk" element={<Talk />} />
                <Route path="/applicant" element={<Applicant />} />
                <Route path="/upi" element={<UpiUpload />} />
                <Route path="/test" element={<Psychometric />} />
                <Route path="/result" element={<Result />} />
                <Route path="/admin" element={<Admin />} />
                <Route path="/admin/:id" element={<Admin />} />
              </Routes>
            </main>
          </div>

          <ContextPanel />
        </div>
      )}
    </AppCtx.Provider>
  );
}

export const useApp = () => useContext(AppCtx);
