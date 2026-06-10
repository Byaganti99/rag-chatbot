# Training Session Chat Assistant (LangGraph + RAG + SQL)

A chat assistant for a training program. It answers two kinds of questions:

- **Knowledge questions** ("What was covered in LangChain Fundamentals?") → answered with **RAG** over a **pgvector** store (same Postgres DB).
- **Status questions** ("What topics are pending?", "Which sessions were completed this week?") → answered by an **agent that queries a structured SQL database**.

A **LangGraph** workflow classifies the intent and routes to the right branch.

```
HTML Schedule ─┐
Completion     ├─► ETL Pipeline ─┬─► Structured tables (Postgres)
Emails        ─┘                 └─► Vector embeddings (pgvector)
                                          │
                  Student Question ─► LangGraph Agent ─► Gemini ─► Answer
                                       │
                              classify_intent
                              ┌────────┴────────┐
                          status            knowledge
                          query_database   retrieve_knowledge
                              └────────┬────────┘
                                generate_answer
```

## Tech (all free / local — no AWS, no Bedrock)

| Concern | Choice |
|---|---|
| LLM + embeddings | Google **Gemini** (`gemini-2.5-flash`, `gemini-embedding-001`) — free API key |
| Orchestration | **LangGraph** |
| Vector DB | **pgvector** (Postgres extension — same DB as structured data) |
| Structured DB | **PostgreSQL** via SQLAlchemy |
| API | **FastAPI** |
| UI | **React** (CDN, no build step) |

> The HTML schedule and completion emails are **sample files in `data/`**. Replace
> them with real data later. In a production AWS deployment these live in **S3** and
> the ETL reads them from there — only `parse_schedule.py` / `parse_emails.py` change.

## Setup

```bash
cd RAGProject
source .venv/bin/activate          # the venv already exists
pip install -r requirements.txt

cp .env.example .env               # then edit .env and paste your Gemini key
```

Get a free Gemini key: https://aistudio.google.com/app/apikey

## Run the ETL (builds both databases)

```bash
python -m src.etl.run_etl
```

This parses `data/sample_schedule.html` + `data/emails/*.txt`, upserts the
`sessions` table, and ingests knowledge documents into pgvector. Re-run it any time
new data arrives (it is idempotent).

## Start the app

```bash
uvicorn src.api.main:app --reload --port 8000
```

Open **http://localhost:8000** for the chat UI.

## Try it from the CLI (no server)

```bash
python -m src.cli "What topics are pending?"
python -m src.cli "What was covered in the LangChain Fundamentals session?"
```

## Project layout

```
src/
  config.py            settings + .env loading
  llm.py               Gemini chat + embeddings factory
  db/                  SQLAlchemy model + guarded read-only SQL
  vectorstore/         pgvector store
  etl/                 parse_schedule, parse_emails, run_etl (orchestrator)
  agent/               state, nodes, graph  (the LangGraph workflow)
  api/main.py          FastAPI: /api/chat + serves the React UI
  cli.py               ask questions from the terminal
frontend/index.html    React chat UI
data/                  sample schedule + emails (replace with real data)
```

## Sample questions

- Has the LangGraph session been completed?
- What topics are pending?
- Which sessions were completed this week?
- When is AWS SageMaker training scheduled?
- Show all pending GenAI topics.
- What was covered in the LangChain Fundamentals session?
- Give me a summary of completed sessions.

## Moving to AWS later

| Local (now) | AWS (enterprise) |
|---|---|
| `data/*.html`, `data/emails/` | **S3** bucket |
| `run_etl.py` | **Lambda** triggered on S3 upload |
| Postgres (pgvector) | **Aurora PostgreSQL** with pgvector |
| Gemini embeddings | **Titan** via Bedrock |
| pgvector | **OpenSearch** vector DB |
| Gemini chat | **Bedrock** Claude |

The application code (ETL transform, LangGraph agent, FastAPI) stays the same.
