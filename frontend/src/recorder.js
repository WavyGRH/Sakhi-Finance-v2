// Microphone capture + speech-to-text for the "Talk to Sakhi" voice flow.
// Records via MediaRecorder, posts the audio to /api/stt (Groq Whisper), and maps a spoken
// answer to a question option via /api/voice/classify. Degrades clearly when there is no mic.

export function micSupported() {
  return (
    typeof navigator !== "undefined" &&
    !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia) &&
    typeof window !== "undefined" &&
    !!window.MediaRecorder
  );
}

// Start recording; returns a handle whose stop() resolves to an audio Blob.
export async function startRecording() {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const rec = new MediaRecorder(stream);
  const chunks = [];
  rec.ondataavailable = (e) => {
    if (e.data && e.data.size) chunks.push(e.data);
  };
  rec.start();
  return {
    stop: () =>
      new Promise((resolve) => {
        rec.onstop = () => {
          stream.getTracks().forEach((tr) => tr.stop());
          resolve(new Blob(chunks, { type: rec.mimeType || "audio/webm" }));
        };
        rec.stop();
      }),
  };
}

export async function transcribe(blob, lang) {
  const ext = (blob.type || "").includes("ogg") ? "ogg" : "webm";
  const fd = new FormData();
  fd.append("file", blob, `voice.${ext}`);
  fd.append("lang", lang);
  const r = await fetch("/api/stt", { method: "POST", body: fd });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: "Could not hear you" }));
    throw new Error(err.detail || "Could not hear you");
  }
  return (await r.json()).text || "";
}

export async function classifyAnswer(prompt, options, said, lang) {
  const r = await fetch("/api/voice/classify", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ prompt, options, said, lang }),
  });
  if (!r.ok) return "";
  return (await r.json()).key || "";
}
