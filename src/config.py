"""Central configuration, loaded from environment / .env."""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Project root = two levels up from this file (src/config.py -> RAGProject/)
ROOT = Path(__file__).resolve().parent.parent


def _path(env_value: str) -> str:
    """Resolve a possibly-relative path against the project root."""
    p = Path(env_value)
    return str(p if p.is_absolute() else ROOT / p)


GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")
GEMINI_CHAT_MODEL = os.getenv("GEMINI_CHAT_MODEL", "gemini-2.5-flash")
GEMINI_EMBED_MODEL = os.getenv("GEMINI_EMBED_MODEL", "models/gemini-embedding-001")

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./training.db")
if DATABASE_URL.startswith("sqlite:///./"):
    # make the sqlite path absolute so it works regardless of CWD
    DATABASE_URL = "sqlite:///" + _path(DATABASE_URL.replace("sqlite:///", "", 1))

SCHEDULE_HTML_PATH = _path(os.getenv("SCHEDULE_HTML_PATH", "./data/data-ai-training-course1.html"))
EMAILS_DIR = _path(os.getenv("EMAILS_DIR", "./data/emails"))
VECTOR_COLLECTION = "training_knowledge"

_today_override = os.getenv("TODAY_OVERRIDE", "").strip()


def today() -> date:
    """Return 'today', honoring TODAY_OVERRIDE for deterministic demos."""
    if _today_override:
        return date.fromisoformat(_today_override)
    return date.today()


def require_api_key() -> None:
    if not GOOGLE_API_KEY:
        raise RuntimeError(
            "GOOGLE_API_KEY is not set. Copy .env.example to .env and add your "
            "free Gemini key from https://aistudio.google.com/app/apikey"
        )
