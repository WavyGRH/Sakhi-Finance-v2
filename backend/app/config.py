import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# Load backend/.env (if present) so the LLM provider, model, and API key can live in a
# file instead of shell exports. Copy backend/.env.example to backend/.env to configure.
# Safe no-op if python-dotenv or the file is missing.
try:
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env")
except Exception:
    pass

DATA_DIR = BASE_DIR / "data"
MODELS_DIR = DATA_DIR / "models"
PDF_DIR = DATA_DIR / "synthetic_pdfs"
AUDIO_DIR = DATA_DIR / "audio"
DB_PATH = DATA_DIR / "sakhi.db"

PD_MODEL_PATH = MODELS_DIR / "pd_model.lgb"
PD_CALIBRATOR_PATH = MODELS_DIR / "pd_calibrator.joblib"
FEATURE_LIST_PATH = MODELS_DIR / "features.json"
TRAIN_DATA_PATH = MODELS_DIR / "train.csv"

# Tier boundaries on the calibrated PD. Set from the calibrated population distribution
# (honest AUC ~0.68 compresses PD around the base rate), giving population shares of
# roughly A 32% / B 20% / C 30% / D 18%.
TIER_THRESHOLDS = {
    "A": 0.28,
    "B": 0.34,
    "C": 0.42,
    "D": 1.01,
}

LOAN_AMOUNT_BY_TIER = {
    "A": 100000,
    "B": 50000,
    "C": 20000,
    "D": 0,
}

# LLM-based UPI statement parser (provider-agnostic via LangChain).
# The LLM turns raw statement text into structured transactions, so it handles any
# bank's layout/date format without per-bank rules. Provider and model are swappable so
# the project is not locked to one vendor (Claude, OpenAI, a local Ollama model, etc.).
# Set LLM_PROVIDER + LLM_MODEL and the matching API key (e.g. ANTHROPIC_API_KEY,
# OPENAI_API_KEY) and install the provider package (e.g. `pip install langchain-anthropic`).
# If no provider is configured/reachable, the parser degrades to the offline pdfplumber
# table reader so the demo still runs without a key.
LLM_PARSER_ENABLED = os.getenv("LLM_PARSER_ENABLED", "true").lower() not in ("0", "false", "no")
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq").strip()   # anthropic | openai | ollama | google_genai | groq ...
LLM_MODEL = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile").strip()   # e.g. claude-opus-4-8, gpt-4o, llama-3.3-70b-versatile
LLM_PARSER_MAX_CHARS = int(os.getenv("LLM_PARSER_MAX_CHARS", "60000"))  # cap statement text sent to the model

# Users database (Supabase Postgres) + auth. DATABASE_URL is the Supabase connection string
# (postgresql://...); it and AUTH_SECRET live in backend/.env (gitignored), never committed.
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
AUTH_SECRET = os.getenv("AUTH_SECRET", "sakhi-dev-secret-change-me").strip()
AUTH_TOKEN_HOURS = int(os.getenv("AUTH_TOKEN_HOURS", "12"))
