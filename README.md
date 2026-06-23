# Sakhi — Credit for Bharat

> Alternative credit scoring for the 250M+ Indians excluded by the formal credit system.
> No CIBIL, no documents, just UPI patterns + a 10-question behavioral test, explained in
> plain language and auditable for fairness.

Sakhi takes a UPI statement and a short behavioral test and returns a probability of default,
a tier (A to D), an eligible loan amount, the SHAP drivers behind the decision, and DiCE
counterfactual "how to improve" paths. The model is honest by construction (one feature path,
monotonic constraints, calibrated probabilities) and the whole thing is wrapped in features
built for a real Bharat user: a conversational AI loan officer, a voice-native flow you can
complete by talking in Hindi or English, and a fairness audit a risk officer can read.

## What's in it

**Core credit engine**
- **UPI cash-flow parser** — upload a PDF statement, get the financial-behavior features in
  seconds (income regularity, savings ratio, on-time bill ratio, discretionary spend, EMI
  burden, ATM reliance). Fast pdfplumber reader by default; an optional LLM parser handles
  arbitrary bank layouts.
- **LightGBM PD model** — 9 features, monotonic constraints, Platt-calibrated probabilities,
  tiers as thresholds on the calibrated PD. SHAP drivers per decision; DiCE counterfactuals
  (risk-reducing directions only) for Tier C/D.
- **Vernacular psychometric test** — 10-item EN/HI behavioral assessment grounded in Klinger
  et al. (2013); see [`docs/PSYCHOMETRIC_RESEARCH.md`](docs/PSYCHOMETRIC_RESEARCH.md).

**Explainable, inclusive experience**
- **AI loan officer** — a Groq-powered, tool-calling agent that explains the decision in plain
  language (grounded strictly in the SHAP drivers + counterfactuals, no hallucinated numbers)
  and a live what-if simulator that re-scores through the real model.
- **Talk to Sakhi** — apply entirely by voice in Hindi or English: speech-to-text (Groq
  Whisper), the behavioral test by voice, and the decision read aloud. For users who cannot
  read or type. Every step has a tap fallback.
- **Voice-first "Easy" mode** — every screen read aloud + larger tap targets. Speech is served
  by the backend (gTTS, natural Hindi/English) with offline eSpeak as a fallback, so it works
  regardless of the machine's browser voices.

**Trust + access**
- **Fairness / bias dashboard** — audits the model across gender and region (protected
  attributes the model never sees) and shows that Sakhi closes the women/rural approval gap a
  traditional income gate creates (disparate impact, 80% rule, equal-opportunity, calibration
  by group).
- **Login gate** — username + password (unique usernames, bcrypt-hashed, JWT sessions), users
  stored in **Supabase Postgres**. The whole app sits behind login.
- **Admin dashboard + live "judge" panel** — applications, per-decision SHAP, model metrics,
  fairness, and a sidebar panel that surfaces the trust stats during the demo.

## Stack

- **Backend:** FastAPI · LightGBM · SHAP · DiCE · pdfplumber · SQLite (applications) ·
  Supabase Postgres (users) · Groq (AI officer + Whisper STT) · gTTS + eSpeak (TTS)
- **Frontend:** React 18 · Vite · mobile-first phone frame, wrapped in a desktop demo shell
- **Auth:** bcrypt + JWT, users in Supabase Postgres (SQLAlchemy + psycopg3)

## Setup

**New here? Follow [SETUP.md](SETUP.md)** — full clone-to-run guide with the accounts/keys you
need and troubleshooting. Quick version:

```bash
# 1. Backend (one terminal)
cd backend && python -m venv .venv
# activate: Windows = .venv\Scripts\activate ; macOS/Linux = source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # then fill in DATABASE_URL, GROQ_API_KEY, AUTH_SECRET (see SETUP.md)
uvicorn app.main:app --reload --port 8000

# 2. Frontend (another terminal)
cd frontend && npm install && npm run dev
```

Then open **http://localhost:5173**. The trained model + sample PDFs are committed, so no
training step is needed. You need a **Supabase project** (for login) and a free **Groq API
key** (for the AI officer + voice); **eSpeak NG** is an optional system install for offline
speech. SETUP.md walks through each.

## Demo path (for the pitch)

1. **Log in / Register** — register a username + password, then log in.
2. **Talk to Sakhi** (the headline) — tap the mic and apply by voice in Hindi or English, or
   take the classic tap flow:
3. **Apply** → name + dependents → **UPI Upload** (use a sample at
   `backend/data/synthetic_pdfs/`): `sample_excellent.pdf` → A, `sample_good.pdf` → A,
   `sample_borderline.pdf` → C, `sample_risky.pdf` → D. (Tier also depends on the behavioral
   answers.)
4. **Result** → 100-point score, tier, loan amount, SHAP drivers, counterfactual paths, and the
   **Ask Sakhi** chat + **what-if sliders**.
5. **Admin** (sidebar) → applications, per-decision SHAP, **Model Metrics**, and the
   **Fairness** tab (income-gate baseline vs Sakhi). The right "judge" panel shows live trust
   stats throughout.

## Project layout

```
Sakhi_finance/
├── backend/
│   ├── app/
│   │   ├── main.py                 FastAPI app + routing + startup
│   │   ├── config.py               paths, tiers, LLM + DB config
│   │   ├── db.py                   SQLite: applications
│   │   ├── auth_db.py              Supabase Postgres: users
│   │   ├── routers/{score,officer,voice,auth,admin}.py
│   │   └── services/{upi_parser,llm_parser,psychometric,scoring,calibration,
│   │                  llm,loan_officer,tts,stt,voice_flow,auth}.py
│   ├── data/{psychometric_questions.json, synthetic_pdfs/, models/}
│   ├── scripts/{generate_synthetic_data,train_model,generate_audio}.py
│   ├── requirements.txt
│   └── .env.example                copy to .env (gitignored) and fill in keys
├── frontend/
│   ├── src/
│   │   ├── App.jsx                 auth gate + demo shell
│   │   ├── pages/{Auth,Home,Talk,Applicant,UpiUpload,Psychometric,Result,Admin}.jsx
│   │   ├── components/{LeftNav,ContextPanel,WhatIf,AskSakhi}.jsx
│   │   └── voice.js, recorder.js, api/client.js, i18n/strings.js, styles.css
│   ├── package.json
│   └── vite.config.js
├── docs/{ARCHITECTURE.md, PSYCHOMETRIC_RESEARCH.md}
├── ppt/                            pitch deck (build_pitch.js + .pptx)
├── README.md  ·  SETUP.md
```

## Honest about the data

The model is trained on **25,000 synthetic applicants** whose default labels are a known
function of their features, which proves the pipeline end to end. Production calibration needs
real loan-performance data. The synthetic generator deliberately gives women and rural
applicants lower *documented income* but group-independent *cash-flow discipline*, which is
what lets the fairness dashboard show, honestly, that a cash-flow model includes people an
income gate excludes. Headline numbers live in `backend/data/models/metrics.json` and
`fairness.json`.
