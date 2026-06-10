# Complete Project Walkthrough

---

## 1. How to Bring the Project Up (Commands)

```bash
# Step 1: Clone / navigate to the project
cd RAGProject

# Step 2: Copy the environment file and add your Gemini API key
cp .env.example .env
# Edit .env and paste your key from https://aistudio.google.com/app/apikey

# Step 3: Start everything (Postgres + App) with one command
docker compose up -d --build

# That's it. This single command:
#   a) Starts Postgres with pgvector extension (container: ragproject-db-1)
#   b) Builds the Python app image (installs requirements.txt)
#   c) Runs the ETL pipeline (loads schedule + emails into DB + pgvector)
#   d) Starts the FastAPI server on port 8000
#   e) Serves the React frontend from the SAME server

# Step 4: Open the app
open http://localhost:8000
```

### How the frontend runs

There is **no separate frontend server**. The frontend is a single HTML file
(`frontend/index.html`) that FastAPI serves directly:

- `GET /` → serves `index.html` (the React chat UI)
- `POST /api/chat` → the backend chat endpoint

The React app loads from CDN (`unpkg.com`) — no `npm install`, no build step.
When you type a question in the browser, JavaScript calls `fetch("/api/chat")`
on the **same** server. That's why one `docker compose up` starts everything.

### Useful commands

```bash
docker compose logs -f app       # watch app logs
docker compose down               # stop everything
docker compose up -d --build      # rebuild after code changes
docker compose exec db psql -U training training  # open Postgres shell
```

---

## 2. Why Not S3?

This project stores data files locally in `data/` instead of S3 because:

1. **This is a demo/training project** — adding S3 means everyone needs an AWS
   account, IAM credentials, a bucket, and network access. That's a lot of
   setup just to read 8 files.

2. **Zero external dependencies** — right now you only need Docker and a free
   Gemini API key. No AWS account, no cloud billing, no IAM policies.

3. **The code is designed to swap later** — the only files that read from disk
   are `parse_schedule.py` (reads one HTML file) and `parse_emails.py` (reads
   a folder of .txt files). To move to S3, you change just those two functions
   to read from `boto3` instead of `Path()`. Nothing else changes.

4. **The architecture is identical** — whether files come from a local folder
   or an S3 bucket, the ETL still: parses → upserts to Postgres → embeds into
   pgvector. The data *source* is a detail; the *pipeline* is the point.

| What would change for S3 | What stays the same |
|---|---|
| `parse_schedule.py`: `Path().read_text()` → `s3.get_object()` | ETL orchestrator |
| `parse_emails.py`: `glob("*.txt")` → `s3.list_objects()` | Database models |
| New: `boto3` in requirements.txt | LangGraph agent |
| New: AWS credentials in `.env` | Vector store |
| New: S3 bucket name in config | FastAPI + frontend |

---

## 3. Where is RAG Used?

**RAG = Retrieval Augmented Generation.** It means: before asking the LLM to
answer, first *retrieve* relevant documents, then *augment* the prompt with
them, then *generate* a grounded answer.

### The RAG pipeline in this project has 3 stages:

```
Stage 1 (ETL time):
  Session data → Gemini Embedding Model → vectors → stored in pgvector

Stage 2 (Question time — retrieval):
  User question → Gemini Embedding Model → query vector
  query vector → pgvector similarity search → top 4 matching documents

Stage 3 (Question time — generation):
  Retrieved documents + question → Gemini Chat Model → grounded answer
```

### Exactly which files do RAG:

| RAG step | File | Function |
|---|---|---|
| **Embed & store** documents at ETL time | `src/etl/run_etl.py` | `load_vectors()` |
| **Create embeddings** (the model) | `src/llm.py` | `get_embeddings()` |
| **Store vectors** in Postgres/pgvector | `src/vectorstore/store.py` | `add_documents()` |
| **Retrieve** similar docs at question time | `src/vectorstore/store.py` | `search()` |
| **Augment** the prompt with retrieved context | `src/agent/nodes.py` | `retrieve_knowledge()` |
| **Generate** the grounded answer | `src/agent/nodes.py` | `generate_answer()` |

### When is RAG used vs SQL?

The system handles **two types** of questions differently:

| Question type | Example | Method |
|---|---|---|
| **Status** — "what's pending?" | "Which sessions completed this week?" | SQL query on Postgres |
| **Knowledge** — "what was taught?" | "What was covered in RAG Systems?" | **RAG** on pgvector |

The `classify_intent` node decides which path to take.

---

## 4. File-by-File Explanation

---

### `docker-compose.yml` — Infrastructure definition

```yaml
services:
  db:
    # Uses the official pgvector image = Postgres 16 + the "vector" extension.
    # This one database stores BOTH structured tables AND vector embeddings.
    image: pgvector/pgvector:pg16
    environment:
      POSTGRES_USER: training      # DB username
      POSTGRES_PASSWORD: training  # DB password
      POSTGRES_DB: training        # Database name created on first start
    ports:
      - "5440:5432"  # Map host port 5440 → container 5432 (avoids conflicts)
    volumes:
      - pgdata:/var/lib/postgresql/data  # Persist data across container restarts
    healthcheck:
      # Docker will poll "pg_isready" every 5s. The app container won't start
      # until this reports healthy (up to 10 retries = 50 seconds max wait).
      test: ["CMD-SHELL", "pg_isready -U training"]
      interval: 5s
      timeout: 5s
      retries: 10

  app:
    build: .          # Build from the Dockerfile in the same directory
    ports:
      - "8000:8000"   # Expose the FastAPI server
    env_file:
      - .env          # Load GOOGLE_API_KEY and other settings
    environment:
      # Override DATABASE_URL so the app connects to the "db" container
      # by its Docker network hostname, not localhost.
      DATABASE_URL: postgresql+psycopg://training:training@db:5432/training
    depends_on:
      db:
        condition: service_healthy  # Wait for Postgres to be ready
    restart: unless-stopped         # Auto-restart on crash

volumes:
  pgdata:  # Named volume — data survives "docker compose down"
```

---

### `Dockerfile` — How the app container is built

```dockerfile
FROM python:3.13-slim          # Minimal Python image (no extras)
WORKDIR /app                   # All commands run from /app inside the container
COPY requirements.txt .        # Copy deps file first (Docker caches this layer)
RUN pip install --no-cache-dir -r requirements.txt  # Install Python packages
COPY . .                       # Copy all project files into the container

EXPOSE 8000                    # Document that we listen on 8000

# On container start: first run the ETL to load data, then start the web server
CMD ["sh", "-c", "python -m src.etl.run_etl && uvicorn src.api.main:app --host 0.0.0.0 --port 8000"]
```

---

### `requirements.txt` — Python dependencies

```
langgraph>=0.2.0                # The graph framework for the agent workflow
langchain>=0.3.0                # Base LangChain abstractions
langchain-core>=0.3.0           # Core types: Document, messages, etc.
langchain-google-genai>=2.0.0   # Google Gemini chat + embedding wrappers

SQLAlchemy>=2.0.0               # ORM for Postgres (models, queries)
psycopg[binary]>=3.1.0          # Postgres driver (psycopg3)
langchain-postgres>=0.0.12      # PGVector wrapper for LangChain

beautifulsoup4>=4.12.0          # HTML parser (for the schedule)
lxml>=5.0.0                     # Fast HTML parsing backend for BeautifulSoup

fastapi>=0.115.0                # Web framework for the API
uvicorn[standard]>=0.30.0       # ASGI server to run FastAPI
pydantic>=2.0.0                 # Request/response validation
python-dotenv>=1.0.0            # Load .env file into environment variables
```

---

### `.env.example` — Environment variables template

```bash
GOOGLE_API_KEY="..."                    # Your Gemini API key (authentication)
GEMINI_CHAT_MODEL=gemini-2.5-flash     # Which model generates text answers
GEMINI_EMBED_MODEL=models/gemini-embedding-001  # Which model creates vectors
DATABASE_URL=postgresql+psycopg://training:training@localhost:5432/training
SCHEDULE_HTML_PATH=./data/sample_schedule.html   # Where to find the schedule
EMAILS_DIR=./data/emails                         # Where to find the emails
TODAY_OVERRIDE=2026-06-10              # Fake "today" for reproducible demos
```

---

### `src/config.py` — Central configuration

```python
"""Central configuration, loaded from environment / .env."""
from __future__ import annotations           # Allow modern type hints in older Python

import os                                     # Read environment variables
from datetime import date                     # Date type for today()
from pathlib import Path                      # File path handling

from dotenv import load_dotenv                # Load .env file into os.environ

load_dotenv()                                 # Actually read the .env file now

# Project root = two levels up from this file (src/config.py -> RAGProject/)
ROOT = Path(__file__).resolve().parent.parent


def _path(env_value: str) -> str:
    """Resolve a possibly-relative path against the project root."""
    # If someone writes "./data/emails", make it absolute so it works
    # regardless of which directory you run the command from.
    p = Path(env_value)
    return str(p if p.is_absolute() else ROOT / p)


# --- Settings loaded from environment (with sensible defaults) ---
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")
GEMINI_CHAT_MODEL = os.getenv("GEMINI_CHAT_MODEL", "gemini-2.5-flash")
GEMINI_EMBED_MODEL = os.getenv("GEMINI_EMBED_MODEL", "models/gemini-embedding-001")

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./training.db")
if DATABASE_URL.startswith("sqlite:///./"):
    # Make the sqlite path absolute (fallback for running without Postgres)
    DATABASE_URL = "sqlite:///" + _path(DATABASE_URL.replace("sqlite:///", "", 1))

SCHEDULE_HTML_PATH = _path(os.getenv("SCHEDULE_HTML_PATH", "./data/sample_schedule.html"))
EMAILS_DIR = _path(os.getenv("EMAILS_DIR", "./data/emails"))
VECTOR_COLLECTION = "training_knowledge"       # Name of the pgvector collection

_today_override = os.getenv("TODAY_OVERRIDE", "").strip()


def today() -> date:
    """Return 'today', honoring TODAY_OVERRIDE for deterministic demos."""
    # In demos we want consistent answers ("this week" always means the same week)
    if _today_override:
        return date.fromisoformat(_today_override)
    return date.today()


def require_api_key() -> None:
    """Raise a clear error if the user forgot to set their API key."""
    if not GOOGLE_API_KEY:
        raise RuntimeError(
            "GOOGLE_API_KEY is not set. Copy .env.example to .env and add your "
            "free Gemini key from https://aistudio.google.com/app/apikey"
        )
```

---

### `src/llm.py` — Gemini LLM + Embeddings factory

```python
"""Gemini LLM + embeddings factory (free tier)."""
from __future__ import annotations

from functools import lru_cache               # Cache so we create only one instance

from langchain_google_genai import (
    ChatGoogleGenerativeAI,                   # Wrapper for Gemini chat model
    GoogleGenerativeAIEmbeddings,             # Wrapper for Gemini embedding model
)

from src.config import (
    GEMINI_CHAT_MODEL,                        # "gemini-2.5-flash"
    GEMINI_EMBED_MODEL,                       # "models/gemini-embedding-001"
    GOOGLE_API_KEY,                           # Your API key
    require_api_key,                          # Fail fast if key is missing
)


@lru_cache(maxsize=1)                         # Create only once, reuse forever
def get_llm() -> ChatGoogleGenerativeAI:
    """Return the Gemini chat model (used for answering questions + generating SQL)."""
    require_api_key()
    return ChatGoogleGenerativeAI(
        model=GEMINI_CHAT_MODEL,              # Which Gemini model to use
        google_api_key=GOOGLE_API_KEY,        # Authenticate with Google
        temperature=0.1,                      # Low = more deterministic answers
    )


@lru_cache(maxsize=1)
def get_embeddings() -> GoogleGenerativeAIEmbeddings:
    """Return the Gemini embedding model (used to turn text → vectors for RAG)."""
    require_api_key()
    return GoogleGenerativeAIEmbeddings(
        model=GEMINI_EMBED_MODEL,             # "models/gemini-embedding-001"
        google_api_key=GOOGLE_API_KEY,        # Same API key, different model
    )
```

**Key distinction**: `get_llm()` returns a *chat* model (takes a question, writes
a text answer). `get_embeddings()` returns an *embedding* model (takes text, returns
a list of numbers). Both use the same API key but do completely different things.

---

### `src/db/models.py` — Database table definition

```python
"""SQLAlchemy models for the structured training database."""
from __future__ import annotations

from datetime import date

from sqlalchemy import Date, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base class all models inherit from. SQLAlchemy uses this to track tables."""
    pass


class Session(Base):
    """One training session (one row per scheduled topic)."""

    __tablename__ = "sessions"                # Actual Postgres table name
    __table_args__ = (
        UniqueConstraint("topic", name="uq_session_topic"),  # No duplicate topics
    )

    # --- Columns ---
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    topic: Mapped[str] = mapped_column(String(200), nullable=False)         # "LangGraph"
    track: Mapped[str] = mapped_column(String(100), nullable=False, default="General")  # "GenAI"/"AWS"
    scheduled_date: Mapped[date] = mapped_column(Date, nullable=False)      # 2026-06-02
    duration: Mapped[str] = mapped_column(String(20), nullable=True)        # "2h"
    description: Mapped[str] = mapped_column(Text, nullable=True)           # From the HTML schedule

    # --- These fields are filled by the ETL when a completion email arrives ---
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")  # "pending" or "completed"
    completed_date: Mapped[date] = mapped_column(Date, nullable=True)       # Date from the email
    summary: Mapped[str] = mapped_column(Text, nullable=True)               # What was actually covered
```

---

### `src/db/database.py` — Database engine + guarded SQL execution

```python
"""Database engine, session factory and a guarded read-only query helper."""
from __future__ import annotations

import re

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session as OrmSession
from sqlalchemy.orm import sessionmaker

from src.config import DATABASE_URL
from src.db.models import Base

# --- Create the database engine (connection pool) ---
_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=_connect_args, future=True)
# sessionmaker creates a factory — calling SessionLocal() gives you a DB session.
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    """Create the 'sessions' table if it doesn't exist yet."""
    Base.metadata.create_all(engine)


def get_session() -> OrmSession:
    """Get a new database session (used by ETL and other code)."""
    return SessionLocal()


# --- Schema description: given to the LLM so it can write correct SQL ---
SCHEMA_DESCRIPTION = """
Table: sessions
Columns:
  id              INTEGER  primary key
  topic           TEXT     e.g. 'LangGraph', 'AWS SageMaker'
  track           TEXT     e.g. 'GenAI', 'AWS'
  scheduled_date  DATE     ISO format 'YYYY-MM-DD'
  duration        TEXT     e.g. '2h'
  description     TEXT     short description of the session
  status          TEXT     either 'pending' or 'completed'
  completed_date  DATE     date the session was completed (NULL if pending)
  summary         TEXT     what was actually covered (from the completion email)
""".strip()

# --- Safety: block any SQL that isn't a pure SELECT ---
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|truncate|attach|"
    r"detach|pragma|grant|revoke)\b",
    re.IGNORECASE,
)


def run_read_only_sql(sql: str, limit: int = 100) -> list[dict]:
    """Execute a single SELECT statement. Raises on anything else.

    This is the SAFETY GUARD around LLM-generated SQL:
    - Only SELECT is allowed (no INSERT/UPDATE/DELETE)
    - No multi-statement queries (no semicolons in the middle)
    - A row cap prevents returning huge result sets
    """
    cleaned = sql.strip().rstrip(";").strip()
    if ";" in cleaned:
        raise ValueError("Multiple SQL statements are not allowed.")
    if not cleaned.lower().startswith("select"):
        raise ValueError("Only SELECT statements are allowed.")
    if _FORBIDDEN.search(cleaned):
        raise ValueError("SQL contains a forbidden keyword.")

    with engine.connect() as conn:
        result = conn.execute(text(cleaned))        # Run the SQL
        rows = result.mappings().fetchmany(limit)   # Get up to `limit` rows
        return [dict(r) for r in rows]              # Convert to list of dicts
```

---

### `src/vectorstore/store.py` — pgvector store (THIS IS THE RAG STORAGE)

```python
"""pgvector store for training knowledge (RAG retrieval side).

Vectors live in the SAME Postgres database as the structured tables — no
separate vector service. The `vector` extension is created automatically.
"""
from __future__ import annotations

from langchain_core.documents import Document
from langchain_postgres import PGVector             # LangChain's pgvector wrapper

from src.config import DATABASE_URL, VECTOR_COLLECTION
from src.llm import get_embeddings                  # The Gemini embedding model


def get_vectorstore() -> PGVector:
    """Create a connection to the pgvector collection in Postgres."""
    return PGVector(
        embeddings=get_embeddings(),                # Gemini embedding model turns text→vectors
        collection_name=VECTOR_COLLECTION,          # "training_knowledge"
        connection=DATABASE_URL,                    # Same Postgres as the sessions table
        use_jsonb=True,                             # Store document metadata as JSONB
    )


def reset_collection() -> PGVector:
    """Drop and recreate the collection so ETL re-ingest is idempotent."""
    store = get_vectorstore()
    try:
        store.delete_collection()                   # Remove old vectors
    except Exception:
        pass                                        # OK if it doesn't exist yet
    store.create_collection()                       # Create fresh
    return store


def add_documents(docs: list[Document]) -> None:
    """Embed documents and store them in pgvector. THIS IS RAG STEP 1 (indexing)."""
    if not docs:
        return
    # Under the hood: each doc's text → Gemini embedding model → vector → INSERT into Postgres
    get_vectorstore().add_documents(docs)


def search(query: str, k: int = 4) -> list[Document]:
    """Find the k most similar documents to the query. THIS IS RAG STEP 2 (retrieval)."""
    # Under the hood: query text → Gemini embedding model → vector → pgvector similarity search
    return get_vectorstore().similarity_search(query, k=k)
```

---

### `src/etl/parse_schedule.py` — Extract training schedule from HTML

```python
"""Parse the published HTML training schedule into structured records.

This is the only place that knows the schedule's *format*. Swap the file read
for an S3 GetObject later and the rest of the pipeline is unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from bs4 import BeautifulSoup                   # HTML parser

from src.config import SCHEDULE_HTML_PATH        # Path to sample_schedule.html


@dataclass
class ScheduleRow:
    """One row from the schedule HTML table."""
    topic: str              # "LangGraph"
    track: str              # "GenAI"
    scheduled_date: date    # 2026-06-02
    duration: str           # "2h"
    description: str        # Full description text


def load_schedule_html(path: str | None = None) -> str:
    """Read the HTML file from disk. (Swap this for S3 later.)"""
    return Path(path or SCHEDULE_HTML_PATH).read_text(encoding="utf-8")


def parse_schedule(html: str | None = None) -> list[ScheduleRow]:
    """Parse the <table> in the HTML into a list of ScheduleRow objects."""
    if html is None:
        html = load_schedule_html()
    soup = BeautifulSoup(html, "html.parser")

    # Find the table (by id="schedule" or just the first <table>)
    table = soup.find("table", id="schedule") or soup.find("table")
    if table is None:
        return []

    rows: list[ScheduleRow] = []
    body = table.find("tbody") or table
    for tr in body.find_all("tr"):                      # Each <tr> = one session
        cells = [td.get_text(strip=True) for td in tr.find_all("td")]
        if len(cells) < 3:
            continue                                     # Skip header rows
        d, topic, track = cells[0], cells[1], cells[2]   # Date, Topic, Track
        duration = cells[3] if len(cells) > 3 else ""
        description = cells[4] if len(cells) > 4 else ""
        rows.append(
            ScheduleRow(
                topic=topic,
                track=track,
                scheduled_date=date.fromisoformat(d),    # "2026-06-02" → date object
                duration=duration,
                description=description,
            )
        )
    return rows
```

---

### `src/etl/parse_emails.py` — Extract completion info from emails

```python
"""Parse daily session-completion emails into structured updates.

Each email is a plain-text file with 'Header: value' lines and a body.
Swap the directory walk for an IMAP/SES/S3 source later.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from src.config import EMAILS_DIR                    # "./data/emails"


@dataclass
class CompletionEmail:
    """Parsed data from one completion email."""
    completed_date: date    # When the session was completed
    topic: str              # Which session ("LangGraph")
    status: str             # "completed"
    summary: str            # Body text describing what was covered


def _parse_one(text: str) -> CompletionEmail | None:
    """Parse a single email's text into a CompletionEmail."""
    headers: dict[str, str] = {}
    body_lines: list[str] = []
    in_body = False

    for line in text.splitlines():
        # Parse header lines like "Session Topic: LangGraph"
        if not in_body and ":" in line and not line.startswith(" "):
            key, _, value = line.partition(":")
            key = key.strip().lower()
            if key in {"date", "subject", "session topic", "status"}:
                headers[key] = value.strip()
                continue
        # First blank line after headers = start of body
        if not in_body and line.strip() == "" and headers:
            in_body = True
            continue
        if in_body:
            body_lines.append(line)

    topic = headers.get("session topic")
    raw_date = headers.get("date")
    if not topic or not raw_date:
        return None                                      # Skip malformed emails

    # Join body lines into one summary string, stripping greeting/signoff
    summary = " ".join(l.strip() for l in body_lines if l.strip())
    summary = summary.replace("Hi team,", "").replace("Regards, Training Team", "").strip()

    return CompletionEmail(
        completed_date=date.fromisoformat(raw_date),
        topic=topic,
        status=headers.get("status", "Completed").lower(),
        summary=summary,
    )


def parse_emails(emails_dir: str | None = None) -> list[CompletionEmail]:
    """Parse all .txt files in the emails directory."""
    directory = Path(emails_dir or EMAILS_DIR)
    if not directory.exists():
        return []
    out: list[CompletionEmail] = []
    for path in sorted(directory.glob("*.txt")):         # Read files in date order
        parsed = _parse_one(path.read_text(encoding="utf-8"))
        if parsed:
            out.append(parsed)
    return out
```

---

### `src/etl/run_etl.py` — ETL Orchestrator (ties it all together)

```python
"""ETL orchestrator.

  Extract : read HTML schedule + completion emails
  Transform: reconcile into Session records
  Load    : upsert into Postgres  AND  ingest knowledge into pgvector
"""
from __future__ import annotations

from langchain_core.documents import Document
from sqlalchemy import select

from src.db.database import get_session, init_db
from src.db.models import Session
from src.etl.parse_emails import parse_emails
from src.etl.parse_schedule import parse_schedule
from src.vectorstore.store import add_documents, reset_collection


def load_structured() -> int:
    """STEP 1: Load schedule + email data into the 'sessions' Postgres table."""
    init_db()                                        # CREATE TABLE IF NOT EXISTS
    schedule = parse_schedule()                      # Parse the HTML schedule
    emails = parse_emails()                          # Parse the completion emails
    completions = {e.topic.lower(): e for e in emails}  # Index emails by topic

    with get_session() as db:
        for row in schedule:
            # Check if this topic already exists in the DB
            existing = db.scalar(select(Session).where(Session.topic == row.topic))
            if existing is None:
                existing = Session(topic=row.topic)   # New session
                db.add(existing)

            # Always update from the schedule
            existing.track = row.track
            existing.scheduled_date = row.scheduled_date
            existing.duration = row.duration
            existing.description = row.description

            # If we have a completion email for this topic, mark it completed
            email = completions.get(row.topic.lower())
            if email:
                existing.status = "completed"
                existing.completed_date = email.completed_date
                existing.summary = email.summary
            elif existing.status != "completed":
                existing.status = "pending"

        db.commit()
    return len(schedule)


def load_vectors() -> int:
    """STEP 2: Build the RAG knowledge base in pgvector.

    For each session, create a Document with all its info and embed it.
    This is what makes knowledge questions ("What was covered in...?") work.
    """
    reset_collection()                               # Clear old vectors

    with get_session() as db:
        sessions = list(db.scalars(select(Session))) # Load all sessions from DB

    docs: list[Document] = []
    for s in sessions:
        # Build a text document for each session containing all its info
        parts = [
            f"Session topic: {s.topic}",
            f"Track: {s.track}",
            f"Scheduled date: {s.scheduled_date.isoformat()}",
            f"Status: {s.status}",
        ]
        if s.description:
            parts.append(f"Description: {s.description}")
        if s.summary:
            parts.append(f"What was covered: {s.summary}")
        docs.append(
            Document(
                page_content="\n".join(parts),       # The text that gets embedded
                metadata={                           # Stored alongside the vector
                    "topic": s.topic,
                    "track": s.track,
                    "status": s.status,
                    "scheduled_date": s.scheduled_date.isoformat(),
                },
            )
        )

    add_documents(docs)                              # Embed all docs + store in pgvector
    return len(docs)


def run() -> None:
    """Run the full ETL pipeline."""
    n_rows = load_structured()
    print(f"[ETL] Structured DB: upserted {n_rows} sessions.")
    n_docs = load_vectors()
    print(f"[ETL] Vector DB: ingested {n_docs} knowledge documents.")
    print("[ETL] Done.")


if __name__ == "__main__":
    run()
```

---

### `src/agent/state.py` — LangGraph shared state

```python
"""Shared state passed between LangGraph nodes."""
from __future__ import annotations

from typing import Literal, TypedDict

Intent = Literal["status", "knowledge"]       # Only two possible intents


class AgentState(TypedDict, total=False):
    """Every node reads from and writes to this dict. LangGraph merges updates."""
    question: str          # the user's question (input)
    intent: Intent         # "status" or "knowledge" — set by the classifier
    sql: str               # generated SQL query (status branch only)
    db_rows: list[dict]    # rows returned from the DB (status branch only)
    context: str           # retrieved knowledge text (knowledge branch only)
    answer: str            # final natural-language answer (output)
    error: str             # any error message captured along the way
```

---

### `src/agent/nodes.py` — LangGraph node implementations (the brain)

```python
"""LangGraph node implementations.

Flow:  classify_intent -> (query_database | retrieve_knowledge) -> generate_answer
"""
from __future__ import annotations
import json
from langchain_core.messages import HumanMessage, SystemMessage
from src.agent.state import AgentState
from src.config import today
from src.db.database import SCHEMA_DESCRIPTION, run_read_only_sql
from src.llm import get_llm
from src.vectorstore.store import search


def _strip_code_fence(text: str) -> str:
    """The LLM sometimes wraps SQL in ```sql ... ```. Remove those fences."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1] if "\n" in text else text
        text = text.rsplit("```", 1)[0]
    return text.strip().strip("`").strip()


# -----------------------------------------------------------------------
# NODE 1: classify_intent — decide which branch to take
# -----------------------------------------------------------------------
# Uses simple keyword matching instead of an LLM call.
# This saves an API call (free tier = 5 req/min) and is fast + deterministic.

_STATUS_WORDS = (
    "pending", "complete", "completed", "done", "finished", "schedule",
    "scheduled", "when", "this week", "today", "upcoming", "remaining",
    "left", "status", "which session", "how many",
)
_KNOWLEDGE_WORDS = (
    "covered", "cover", "explain", "what is", "concept", "taught", "learn", "about"
)


def classify_intent(state: AgentState) -> AgentState:
    """Look at the question keywords and decide: status or knowledge?"""
    q = state["question"].lower()
    if any(w in q for w in _STATUS_WORDS):
        intent = "status"           # → will go to query_database
    elif any(w in q for w in _KNOWLEDGE_WORDS):
        intent = "knowledge"        # → will go to retrieve_knowledge (RAG)
    else:
        intent = "knowledge"        # Default to RAG if unsure
    return {"intent": intent}


# -----------------------------------------------------------------------
# NODE 2a: query_database — text-to-SQL for status questions
# -----------------------------------------------------------------------
SQL_SYSTEM = """You translate a question into a single SQLite SELECT query.

{schema}

Rules:
- Output ONLY the SQL, no explanation, no markdown fences.
- SELECT statements only. Never modify data.
- Today's date is {today}. Use it for "this week", "today", "upcoming", etc.
- "this week" = Monday through Sunday of the week containing today.
- Match topics/tracks case-insensitively with LIKE.
- Status values are exactly 'pending' or 'completed'."""


def query_database(state: AgentState) -> AgentState:
    """Ask the LLM to write SQL, then run it against Postgres."""
    llm = get_llm()
    # Give the LLM the table schema + today's date so it can write correct SQL
    system = SQL_SYSTEM.format(schema=SCHEMA_DESCRIPTION, today=today().isoformat())
    resp = llm.invoke(
        [SystemMessage(content=system), HumanMessage(content=state["question"])]
    )
    # Extract the SQL from the LLM's response (strip markdown fences if any)
    sql = _strip_code_fence(resp.content if isinstance(resp.content, str) else str(resp.content))
    try:
        rows = run_read_only_sql(sql)            # Execute the SQL (read-only guard!)
        return {"sql": sql, "db_rows": rows}
    except Exception as exc:
        return {"sql": sql, "db_rows": [], "error": f"SQL execution failed: {exc}"}


# -----------------------------------------------------------------------
# NODE 2b: retrieve_knowledge — RAG retrieval for knowledge questions
# -----------------------------------------------------------------------
def retrieve_knowledge(state: AgentState) -> AgentState:
    """Search pgvector for documents similar to the question. THIS IS RAG RETRIEVAL."""
    docs = search(state["question"], k=4)        # Get 4 most similar documents
    # Join their text into one context string
    context = "\n\n---\n\n".join(d.page_content for d in docs)
    return {"context": context}


# -----------------------------------------------------------------------
# NODE 3: generate_answer — final LLM call with retrieved context
# -----------------------------------------------------------------------
ANSWER_SYSTEM = """You are a helpful training-program assistant.
Answer the student's question using ONLY the provided context.
Be concise and friendly. If the context does not contain the answer, say so
plainly instead of guessing. Today's date is {today}."""


def generate_answer(state: AgentState) -> AgentState:
    """Take the retrieved context (SQL rows or RAG docs) and generate a human answer."""
    llm = get_llm()

    if state.get("intent") == "status":
        # Status branch: context = SQL query results
        rows = state.get("db_rows", [])
        context = (
            "These rows are the exact answer to the question, already filtered by "
            "this SQL query:\n"
            f"{state.get('sql', '(none)')}\n\n"
            "Result rows (JSON):\n" + json.dumps(rows, indent=2, default=str)
        )
        if state.get("error"):
            context += f"\n\nNote: {state['error']}"
    else:
        # Knowledge branch (RAG): context = retrieved documents
        context = "Course knowledge context:\n" + (state.get("context") or "(no context found)")

    resp = llm.invoke(
        [
            SystemMessage(content=ANSWER_SYSTEM.format(today=today().isoformat())),
            HumanMessage(content=f"Context:\n{context}\n\nQuestion: {state['question']}"),
        ]
    )
    answer = resp.content if isinstance(resp.content, str) else str(resp.content)
    return {"answer": answer.strip()}
```

---

### `src/agent/graph.py` — LangGraph workflow assembly

```python
"""Assemble the LangGraph workflow.

    Student Question
          |
    classify_intent         ← Node 1: which branch?
       /        \
  status      knowledge
     |             |
query_database  retrieve_knowledge  ← Node 2a or 2b
       \        /
     generate_answer        ← Node 3: LLM writes the final answer
          |
      Final Answer
"""
from __future__ import annotations
from functools import lru_cache
from langgraph.graph import END, START, StateGraph
from src.agent.nodes import (
    classify_intent,
    generate_answer,
    query_database,
    retrieve_knowledge,
)
from src.agent.state import AgentState


def _route(state: AgentState) -> str:
    """After classify_intent, pick the next node based on the intent."""
    return "query_database" if state.get("intent") == "status" else "retrieve_knowledge"


def build_graph():
    """Wire up the 4 nodes into a LangGraph StateGraph."""
    g = StateGraph(AgentState)

    # Register all 4 nodes
    g.add_node("classify_intent", classify_intent)
    g.add_node("query_database", query_database)
    g.add_node("retrieve_knowledge", retrieve_knowledge)
    g.add_node("generate_answer", generate_answer)

    # START → classify_intent (always runs first)
    g.add_edge(START, "classify_intent")

    # classify_intent → EITHER query_database OR retrieve_knowledge
    g.add_conditional_edges(
        "classify_intent",
        _route,
        {"query_database": "query_database", "retrieve_knowledge": "retrieve_knowledge"},
    )

    # Both branches → generate_answer
    g.add_edge("query_database", "generate_answer")
    g.add_edge("retrieve_knowledge", "generate_answer")

    # generate_answer → END
    g.add_edge("generate_answer", END)

    return g.compile()                           # Compile into a runnable


@lru_cache(maxsize=1)
def get_agent():
    """Build the graph once and reuse it for every question."""
    return build_graph()


def ask(question: str) -> dict:
    """Run the full graph for one question and return the final state."""
    agent = get_agent()
    result = agent.invoke({"question": question})
    return result
```

---

### `src/api/main.py` — FastAPI server (backend + frontend)

```python
"""FastAPI app: serves the chat endpoint and the React UI."""
from __future__ import annotations
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from src.agent.graph import ask
from src.config import ROOT

app = FastAPI(title="Training Assistant", version="1.0.0")

# Allow requests from any origin (for local dev)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIR = ROOT / "frontend"


class ChatRequest(BaseModel):
    """Incoming request body: { "question": "What topics are pending?" }"""
    question: str


class ChatResponse(BaseModel):
    """Response body sent back to the browser."""
    answer: str
    intent: str | None = None     # "status" or "knowledge"
    sql: str | None = None        # The SQL query (if status branch)
    error: str | None = None      # Error message (if something went wrong)


@app.get("/api/health")
def health() -> dict:
    """Simple health check endpoint."""
    return {"status": "ok"}


@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    """Main chat endpoint — runs the LangGraph agent and returns the answer."""
    try:
        state = ask(req.question)                    # Run the full LangGraph workflow
    except Exception as exc:
        msg = str(exc)
        # Give a friendly message for rate limiting (free tier = 5 req/min)
        if "RESOURCE_EXHAUSTED" in msg or "429" in msg:
            friendly = ("I'm being rate-limited by the free Gemini tier "
                        "(5 requests/min). Please wait ~30 seconds and try again.")
        else:
            friendly = "Sorry, something went wrong while answering. Please try again."
        return ChatResponse(answer=friendly, error=msg)

    return ChatResponse(
        answer=state.get("answer", "Sorry, I couldn't generate an answer."),
        intent=state.get("intent"),
        sql=state.get("sql"),
        error=state.get("error"),
    )


# Serve the React UI at "/"
@app.get("/")
def index() -> FileResponse:
    """When you visit http://localhost:8000, this serves index.html."""
    return FileResponse(str(FRONTEND_DIR / "index.html"))


# Serve any static files (CSS, JS, images) from the frontend directory
if Path(FRONTEND_DIR).exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
```

---

### `src/cli.py` — Terminal interface (for testing without the browser)

```python
"""Ask the agent a question from the terminal.

    python -m src.cli "What topics are pending?"
"""
from __future__ import annotations
import sys
from src.agent.graph import ask


def main() -> None:
    if len(sys.argv) < 2:
        print('Usage: python -m src.cli "your question"')
        raise SystemExit(1)
    question = " ".join(sys.argv[1:])
    state = ask(question)                # Run the full LangGraph workflow
    print(f"\nQ: {question}")
    print(f"[intent: {state.get('intent')}]")
    if state.get("sql"):
        print(f"[sql: {state['sql']}]")
    if state.get("error"):
        print(f"[error: {state['error']}]")
    print(f"\nA: {state.get('answer')}\n")


if __name__ == "__main__":
    main()
```

---

### `frontend/index.html` — React chat UI (single file, no build step)

```html
<!-- Loads React 18 + Babel from CDN — no npm, no webpack, no build step -->
<script src="https://unpkg.com/react@18/..."></script>
<script src="https://unpkg.com/react-dom@18/..."></script>
<script src="https://unpkg.com/@babel/standalone/babel.min.js"></script>
```

The entire React app is in a `<script type="text/babel">` tag:
- **State**: `messages` array, `input` string, `loading` boolean
- **send()**: POSTs to `/api/chat` with `{ question: "..." }`, appends the answer
- **Sample chips**: Clickable question buttons at the bottom
- **No build step**: Babel compiles JSX in the browser. For a demo this is fine.

---

### `data/sample_schedule.html` — The training schedule (input data)

An HTML `<table>` with 10 rows, one per session:
- Date, Topic, Track (GenAI/AWS), Duration, Description
- This is parsed by `parse_schedule.py`

### `data/emails/*.txt` — Daily completion emails (input data)

7 text files (June 1–9, not all days). Each has:
- Headers: Date, Subject, Session Topic, Status
- Body: summary of what was taught
- These are parsed by `parse_emails.py`

---

## 5. Complete Data Flow (End to End)

```
data/sample_schedule.html ──► parse_schedule.py ──┐
                                                   ├──► run_etl.py
data/emails/*.txt ──────────► parse_emails.py ────┘
                                                   │
                                    ┌──────────────┴──────────────┐
                                    ▼                              ▼
                            load_structured()                load_vectors()
                            Upserts 10 rows                  Embeds 10 docs
                            into "sessions"                  into pgvector
                            table in Postgres                in same Postgres
                                    │                              │
                                    └──────────────┬──────────────┘
                                                   │
                                    User asks a question via UI
                                                   │
                                          classify_intent
                                           /            \
                                     "status"        "knowledge"
                                         │                │
                                  query_database    retrieve_knowledge ← RAG
                                  (LLM writes SQL)  (pgvector search)
                                         │                │
                                         └──────┬─────────┘
                                                │
                                        generate_answer
                                        (LLM writes reply
                                         grounded in context)
                                                │
                                           ◄ Answer ►
```
