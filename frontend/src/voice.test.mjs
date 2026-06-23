// Plain node check for voice.js (run: node src/voice.test.mjs).
// Covers: engine default, the /api/tts URL, browser-engine voice selection, text-derived
// language, server engine, and browser->server fallback when no voice exists.
import assert from "node:assert";

const utterances = [];
const played = [];
const enV = { name: "Google US English", lang: "en-US" };
const hiV = { name: "Google हिन्दी", lang: "hi-IN" };
let voiceList = [enV, hiV];

const store = {};
globalThis.localStorage = {
  getItem: (k) => (k in store ? store[k] : null),
  setItem: (k, v) => { store[k] = String(v); },
};
globalThis.SpeechSynthesisUtterance = class { constructor(t) { this.text = t; } };
globalThis.Audio = class { constructor(src) { this.src = src; played.push(src); } play() { return Promise.resolve(); } pause() {} };
globalThis.window = {
  speechSynthesis: {
    speak: (u) => utterances.push(u),
    cancel: () => {},
    resume: () => {},
    getVoices: () => voiceList,
    onvoiceschanged: null,
  },
};

const { speak, ttsUrl, getVoiceEngine, setVoiceEngine } = await import("./voice.js");

assert.strictEqual(getVoiceEngine(), "auto", "default engine is auto");
assert.strictEqual(ttsUrl("नमस्ते", "hi"), "/api/tts?lang=hi&text=" + encodeURIComponent("नमस्ते"));

// AUTO: English uses the browser voice (best quality), no server hit.
speak("hello", "en");
assert.strictEqual(utterances.at(-1).voice, enV, "auto+en uses the browser voice");
assert.strictEqual(played.length, 0, "auto+en should not hit the server");

// AUTO: Hindi goes to the server (reliable gTTS), since browser Hindi voices are unreliable.
speak("नमस्ते", "hi");
assert.ok(played.at(-1).startsWith("/api/tts?lang=hi"), "auto+hi hits the server");

// AUTO: language derived from text -> Hindi text routes to the server even with an en hint.
const beforeAuto = played.length;
speak("नमस्ते", "en");
assert.strictEqual(played.length, beforeAuto + 1, "Hindi text -> server even with en hint");

// Forced browser: uses the Hindi browser voice when present.
setVoiceEngine("browser");
speak("नमस्ते", "hi");
assert.strictEqual(utterances.at(-1).voice, hiV, "forced browser uses the Hindi voice");

// Forced server: hits /api/tts for English too.
setVoiceEngine("server");
speak("hello", "en");
assert.ok(played.at(-1).startsWith("/api/tts?lang=en"), "forced server hits /api/tts");

// Forced browser with no matching voice -> server fallback.
setVoiceEngine("browser");
voiceList = [];
const before = played.length;
speak("hello", "en");
assert.strictEqual(played.length, before + 1, "no browser voice -> server fallback");

console.log("voice.js checks passed (engine toggle + fallback + text-derived language)");
