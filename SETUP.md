# Sakhi — Local Setup Guide

Everything needed to clone, configure, and run Sakhi on a laptop. Plan for ~15 minutes plus a
free Supabase project and a free Groq API key.

---

## Prerequisites

| Tool         | Minimum | Check               | Where                                                  |
| ------------ | ------- | ------------------- | ------------------------------------------------------ |
| **Python**   | 3.11+   | `python --version`  | https://www.python.org/downloads/                      |
| **Node.js**  | 18+     | `node --version`    | https://nodejs.org/                                    |
| **Git**      | any     | `git --version`     | https://git-scm.com/downloads                          |
| **eSpeak NG**| any     | `espeak-ng --version` | Windows: `winget install eSpeak-NG.eSpeak-NG` · Linux: `apt install espeak-ng` · macOS: `brew install espeak-ng` |

> **Windows:** during the Python install, check **"Add Python to PATH"**.

You also need two free cloud accounts:

- **Supabase** (login/user database) — https://supabase.com — required for the login gate.
- **Groq** (AI loan officer + voice speech-to-text) — https://console.groq.com — free API key.

> eSpeak NG is the **offline TTS fallback**; the primary voice (gTTS) needs only an internet
> connection. The app still runs without a Groq key, but the AI officer chat and the
> voice "Talk to Sakhi" flow need it.

---

## 1. Clone

```bash
git clone <your-repo-url> Sakhi_finance
cd Sakhi_finance
```

---

## 2. Backend setup (one-time)

```bash
cd backend
python -m venv .venv

# activate the venv
#   Windows (PowerShell):  .venv\Scripts\Activate.ps1
#   Windows (Git Bash):    source .venv/Scripts/activate
#   macOS / Linux:         source .venv/bin/activate

pip install -r requirements.txt     # ~3 min (FastAPI, LightGBM, SHAP, DiCE, gTTS, psycopg, bcrypt, PyJWT, langchain-groq, ...)
```

The trained model (`data/models/pd_model.lgb`), calibrator, `metrics.json`, `fairness.json`,
`train.csv`, and the 4 sample UPI PDFs are committed, so **no training step is needed**.

### Configure secrets (`backend/.env`)

```bash
cp .env.example .env       # in backend/ ; .env is gitignored, never committed
```

Edit `backend/.env`:

```ini
# --- AI loan officer + voice STT (Groq) ---
LLM_PROVIDER=groq
LLM_MODEL=llama-3.3-70b-versatile
GROQ_API_KEY=gsk_...                         # from https://console.groq.com (API Keys)

# --- Login / users database (Supabase Postgres) ---
DATABASE_URL=postgresql://postgres.<ref>:<PASSWORD>@aws-1-<region>.pooler.supabase.com:5432/postgres
AUTH_SECRET=<a long random string>
```

**Getting `DATABASE_URL`:** in your Supabase project click the green **Connect** button →
**Connection string** → pick the **Session pooler** (port 5432, IPv4-safe) → copy the URI →
replace `[YOUR-PASSWORD]` with your database password.

> If your password has special characters (`@ : / # ? %`), **URL-encode them** in the URL
> (`@` → `%40`, `!` → `%21`, etc.) or the connection will misparse.

The `users` table is created automatically on first run. Without `DATABASE_URL`, the auth
endpoints return a clear "User database not configured" error.

> **Note — statement parsing.** The parser uses the offline **pdfplumber** reader (instant on
> the sample PDFs and the demo format). An LLM-based parser for arbitrary bank layouts exists at
> `app/services/llm_parser.py` but is not currently wired into the scoring routes; integrating
> it is a follow-up, not a config flip.

---

## 3. Frontend setup (one-time)

In a **new terminal**:

```bash
cd Sakhi_finance/frontend
npm install        # ~1 min
```

---

## 4. Run

Two terminals.

**Terminal 1 — backend:**
```bash
cd Sakhi_finance/backend
#   re-activate the venv if needed (see step 2)
uvicorn app.main:app --reload --port 8000
```
Expect `Uvicorn running on http://127.0.0.1:8000`.

**Terminal 2 — frontend (dev):**
```bash
cd Sakhi_finance/frontend
npm run dev
```
Expect `Local: http://localhost:5173/`.

> For a clean demo build (no dev double-render), use `npm run build && npm run preview`
> instead; it also serves on `:5173` and proxies `/api`.

**Open http://localhost:5173.**

---

## 5. Demo flow

1. **Register** a username + password → you are returned to the login screen → **Log in**.
   (Usernames are unique; passwords are bcrypt-hashed.)
2. **Talk to Sakhi** (headline): tap **🎤 Talk to Sakhi** on Home, allow the microphone, and
   apply by voice in Hindi or English. Every step also has tap buttons.
3. **Classic flow:** Apply → name + dependents → **UPI Upload** → pick a sample at
   `backend/data/synthetic_pdfs/` (`excellent`/`good` → A, `borderline` → C, `risky` → D; the
   tier also depends on the behavioral answers).
4. **Result:** score, tier, loan amount, SHAP drivers, counterfactual paths, plus **Ask Sakhi**
   (the AI officer, voice + text) and the **what-if sliders**.
5. **Admin** (left sidebar): applications, per-decision SHAP, **Model Metrics**, and the
   **Fairness** tab. On a wide screen the right "judge" panel shows live trust stats.
6. **Voice/Language:** EN/हिं toggle and the **Easy** (voice-first) toggle live in the sidebar;
   a **Voice** control (Auto / Browser / Natural) + **Test** button lets you pick the engine
   that sounds best on your machine. Auto routes Hindi to the server (reliable) and English to
   the browser (best quality).

---

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `python: command not found` | Use `python3`, or reinstall Python with "Add to PATH". |
| `ModuleNotFoundError: No module named 'app'` | Run uvicorn from `backend/`, not `backend/app/`. |
| Login says "User database not configured" | `DATABASE_URL` is missing/empty in `backend/.env`. |
| DB connection fails / times out | Use the Supabase **Session pooler** URI (port 5432), not the Direct connection (often IPv6-only). URL-encode special chars in the password. |
| AI officer chat / Talk voice does nothing | Set `GROQ_API_KEY` in `backend/.env` and restart the backend. |
| Hindi voice is silent | Use the sidebar **Voice → Auto** (or **Natural**) and hit **Test**. Auto sends Hindi to the server (gTTS); browser Hindi voices are often missing/silent. gTTS needs internet; offline it falls back to eSpeak (install eSpeak NG). |
| `Port 8000 already in use` | Stop the other process, or use `--port 8001` (and update `frontend/vite.config.js`). |
| `pip install` fails on `lightgbm`/`psycopg` (Windows) | Install MS Visual C++ Build Tools: https://visualstudio.microsoft.com/visual-cpp-build-tools/ |
| Microphone blocked | Allow mic permission in the browser; the tap fallback works regardless. |

---

## Stopping

- **Ctrl+C** in each terminal. `deactivate` to leave the Python venv.

---

## Project structure

```
Sakhi_finance/
├── backend/         FastAPI · LightGBM · SHAP · DiCE · Groq · Supabase
│   ├── app/         (routers, services, auth_db, db, config)
│   ├── data/        (model, sample PDFs, question bank, fairness.json)
│   └── scripts/     (data gen, training, audio)
├── frontend/        React 18 + Vite (auth gate + demo shell)
│   └── src/         (pages, components, voice/recorder, api, i18n)
├── docs/
│   ├── ARCHITECTURE.md            (system overview)
│   └── PSYCHOMETRIC_RESEARCH.md   (Klinger 2013 basis)
├── README.md  ·  SETUP.md (you are here)
```

See `docs/ARCHITECTURE.md` for how data flows through the system.
