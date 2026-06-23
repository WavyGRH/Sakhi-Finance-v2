// Sakhi speech. Two engines the user can switch between (because audio quality and which
// voices actually work vary by machine, and we cannot guess from the server):
//   - "browser": Web Speech API, preferring Google neural voices (great on Chrome online).
//   - "server":  the backend /api/tts (gTTS, with eSpeak offline fallback).
// The chosen engine is tried first; the other is the automatic fallback. The spoken language
// is derived from the TEXT (Devanagari => Hindi) so a stale hint can never mismatch the voice.

const ENGINE_KEY = "sakhi.voiceEngine2"; // bumped so any earlier forced choice resets to "auto"

function synth() {
  return typeof window !== "undefined" ? window.speechSynthesis : undefined;
}

// Warm Chrome's async voice list.
if (typeof window !== "undefined" && window.speechSynthesis) {
  try { window.speechSynthesis.getVoices(); } catch (_) { /* ignore */ }
  window.speechSynthesis.onvoiceschanged = () => { try { window.speechSynthesis.getVoices(); } catch (_) {} };
}

function detectLang(text, hint) {
  if (/[ऀ-ॿ]/.test(text)) return "hi";
  if (/[A-Za-z]/.test(text)) return "en";
  return hint === "hi" ? "hi" : "en";
}

// "auto" (default): Hindi via the server (gTTS plays reliably; browser Hindi voices are often
// missing/silent), English via the browser (best quality). "browser"/"server" force one engine.
export function getVoiceEngine() {
  try { return localStorage.getItem(ENGINE_KEY) || "auto"; } catch { return "auto"; }
}
export function setVoiceEngine(e) {
  try { localStorage.setItem(ENGINE_KEY, e); } catch (_) { /* ignore */ }
}

export function ttsUrl(text, lang) {
  const l = lang === "hi" ? "hi" : "en";
  return `/api/tts?lang=${l}&text=${encodeURIComponent(text)}`;
}

function pickVoice(useLang) {
  const s = synth();
  const voices = (s && s.getVoices()) || []; // query fresh each time (stale handles can be silent)
  const code = useLang === "hi" ? "hi" : "en";
  const inLang = voices.filter((v) => v.lang && v.lang.toLowerCase().startsWith(code));
  if (!inLang.length) return null;
  return (
    inLang.find((v) => /google/i.test(v.name)) ||
    inLang.find((v) => /natural|neural|online/i.test(v.name)) ||
    inLang[0]
  );
}

let _audio = null;

export function cancelSpeech() {
  if (_audio) { try { _audio.pause(); } catch (_) {} _audio = null; }
  const s = synth();
  if (s) { try { s.cancel(); } catch (_) {} }
}

function browserSpeak(text, useLang) {
  const s = synth();
  if (!s) return false;
  const v = pickVoice(useLang);
  if (!v) return false; // no voice for this language -> let caller fall back
  s.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.voice = v;
  u.lang = v.lang || (useLang === "hi" ? "hi-IN" : "en-IN");
  u.rate = 0.95;
  s.speak(u);
  // Chrome sometimes needs a nudge or it stays silent.
  setTimeout(() => { try { s.resume(); } catch (_) {} }, 120);
  return true;
}

function serverSpeak(text, useLang) {
  if (typeof Audio === "undefined") return false;
  const a = new Audio(ttsUrl(text, useLang));
  _audio = a;
  // If the server audio cannot load or play, fall back to the browser voice for this language.
  const fallback = () => { if (_audio === a) { _audio = null; browserSpeak(text, useLang); } };
  a.onerror = fallback;
  a.play().catch(fallback);
  return true;
}

// Speak `text`. Tries the user's chosen engine, then the other as fallback.
export function speak(text, lang) {
  if (!text) return false;
  cancelSpeech();
  const useLang = detectLang(text, lang);
  const engine = getVoiceEngine();
  // Server first for: forced server, or auto + Hindi (reliable gTTS). Browser first otherwise.
  const serverFirst = engine === "server" || (engine === "auto" && useLang === "hi");
  if (serverFirst) return serverSpeak(text, useLang) || browserSpeak(text, useLang);
  return browserSpeak(text, useLang) || serverSpeak(text, useLang);
}
