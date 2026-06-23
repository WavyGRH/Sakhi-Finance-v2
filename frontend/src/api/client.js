const BASE = "/api";

export async function fetchQuestions(lang) {
  const r = await fetch(`${BASE}/psychometric/questions?lang=${lang}`);
  return r.json();
}

export async function uploadUpi(file) {
  const fd = new FormData();
  fd.append("file", file);
  const r = await fetch(`${BASE}/parse-upi`, { method: "POST", body: fd });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: "Upload failed" }));
    throw new Error(err.detail || "Upload failed");
  }
  return r.json();
}

export async function parseSample(name) {
  const r = await fetch(`${BASE}/parse-sample/${name}`);
  if (!r.ok) throw new Error("sample failed");
  return r.json();
}

export async function submitScore(payload) {
  const r = await fetch(`${BASE}/score`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: "Scoring failed" }));
    throw new Error(err.detail || "Scoring failed");
  }
  return r.json();
}

async function authPost(path, username, password) {
  const r = await fetch(`${BASE}/auth/${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || "Authentication failed");
  return d; // { token, username }
}

export const authRegister = (username, password) => authPost("register", username, password);
export const authLogin = (username, password) => authPost("login", username, password);

export async function authMe(token) {
  const r = await fetch(`${BASE}/auth/me`, { headers: { Authorization: `Bearer ${token}` } });
  if (!r.ok) throw new Error("invalid token");
  return r.json();
}

export async function whatif(payload) {
  const r = await fetch(`${BASE}/whatif`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!r.ok) throw new Error("what-if failed");
  return r.json();
}

export async function explain(payload) {
  const r = await fetch(`${BASE}/explain`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: "Sakhi could not answer" }));
    throw new Error(err.detail || "Sakhi could not answer");
  }
  return r.json();
}

export async function listApplications() {
  const r = await fetch(`${BASE}/admin/applications`);
  return r.json();
}

export async function getApplication(id) {
  const r = await fetch(`${BASE}/admin/applications/${id}`);
  return r.json();
}

export async function getMetrics() {
  const r = await fetch(`${BASE}/admin/metrics`);
  return r.json();
}

export async function getFairness() {
  const r = await fetch(`${BASE}/admin/fairness`);
  if (!r.ok) throw new Error("no fairness report");
  return r.json();
}
