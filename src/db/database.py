"""Database engine, session factory and a guarded read-only query helper."""
from __future__ import annotations

import re

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session as OrmSession
from sqlalchemy.orm import sessionmaker

from src.config import DATABASE_URL
from src.db.models import Base

_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=_connect_args, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    """Create tables if they do not exist."""
    Base.metadata.create_all(engine)


def get_session() -> OrmSession:
    return SessionLocal()


# --- Schema description handed to the LLM for text-to-SQL ---
SCHEMA_DESCRIPTION = """
Table: sessions
Columns:
  id              INTEGER  primary key
  week            TEXT     e.g. 'WK 01', 'WK 07', 'WK 12'
  phase           TEXT     e.g. 'Python+DSA', 'Agents', 'AWS Cloud', 'Capstone'
  topics          TEXT     comma-separated topic list for that week, e.g. 'LLM APIs, Graph Algorithms for Agents, RAG'
  deliverable     TEXT     lab or deliverable for that week
  status          TEXT     either 'pending' or 'completed'
  completed_date  DATE     date the week was completed (NULL if pending)
  summary         TEXT     what was actually covered (from the completion email)
""".strip()

_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|truncate|attach|"
    r"detach|pragma|grant|revoke)\b",
    re.IGNORECASE,
)


def run_read_only_sql(sql: str, limit: int = 100) -> list[dict]:
    """Execute a single SELECT statement. Raises on anything else.

    This is the guard around LLM-generated SQL: only SELECTs are allowed,
    no multi-statement queries, and a row cap is enforced.
    """
    cleaned = sql.strip().rstrip(";").strip()
    if ";" in cleaned:
        raise ValueError("Multiple SQL statements are not allowed.")
    if not cleaned.lower().startswith("select"):
        raise ValueError("Only SELECT statements are allowed.")
    if _FORBIDDEN.search(cleaned):
        raise ValueError("SQL contains a forbidden keyword.")

    with engine.connect() as conn:
        result = conn.execute(text(cleaned))
        rows = result.mappings().fetchmany(limit)
        return [dict(r) for r in rows]
