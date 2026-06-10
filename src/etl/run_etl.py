"""ETL orchestrator.

  Extract : read HTML schedule + completion emails
  Transform: reconcile into Session records
  Load    : upsert into Postgres  AND  ingest knowledge into pgvector

Run with:  python -m src.etl.run_etl
"""
from __future__ import annotations

from langchain_core.documents import Document
from sqlalchemy import select

from src.db.database import get_session, init_db
from src.db.models import Session
from src.etl.parse_emails import parse_emails
from src.etl.parse_schedule import parse_module_content, parse_schedule
from src.vectorstore.store import add_documents, reset_collection


def load_structured() -> int:
    """Upsert weekly schedule rows, then apply completion-email updates."""
    init_db()
    schedule = parse_schedule()
    emails = parse_emails()
    # Index emails by topic keyword for fuzzy matching against weekly topics.
    completions = {e.topic.lower(): e for e in emails}

    with get_session() as db:
        for row in schedule:
            existing = db.scalar(select(Session).where(Session.week == row.week))
            if existing is None:
                existing = Session(week=row.week, topics=row.topics)
                db.add(existing)

            existing.phase = row.phase
            existing.topics = row.topics
            existing.deliverable = row.deliverable

            # Check if any completion email topic appears in this week's topics.
            matched_email = None
            for email_topic, email in completions.items():
                if email_topic in row.topics.lower():
                    matched_email = email
                    break

            if matched_email:
                existing.status = "completed"
                existing.completed_date = matched_email.completed_date
                existing.summary = matched_email.summary
            elif existing.status != "completed":
                existing.status = "pending"

        db.commit()
    return len(schedule)


def load_vectors() -> int:
    """Re-ingest knowledge documents into pgvector. Returns document count.

    Two sources of RAG content:
    1. Weekly schedule rows from the DB (status + topics).
    2. Rich module content (chapters, labs, theory) extracted from the HTML.
    """
    reset_collection()

    # --- Source 1: schedule rows (week status) ---
    with get_session() as db:
        sessions = list(db.scalars(select(Session)))

    docs: list[Document] = []
    for s in sessions:
        parts = [
            f"Week: {s.week}",
            f"Phase: {s.phase}",
            f"Topics: {s.topics}",
            f"Status: {s.status}",
        ]
        if s.deliverable:
            parts.append(f"Deliverable: {s.deliverable}")
        if s.summary:
            parts.append(f"What was covered: {s.summary}")
        docs.append(
            Document(
                page_content="\n".join(parts),
                metadata={
                    "week": s.week,
                    "phase": s.phase,
                    "status": s.status,
                    "source": "schedule",
                },
            )
        )

    # --- Source 2: rich module content (theory, chapters, labs, projects) ---
    module_docs = parse_module_content()
    for m in module_docs:
        docs.append(
            Document(
                page_content=f"{m.title}\n\n{m.body}",
                metadata={
                    "module": m.module_num,
                    "module_name": m.module_name,
                    "content_type": m.content_type,
                    "source": "curriculum",
                },
            )
        )

    add_documents(docs)
    return len(docs)


def run() -> None:
    n_rows = load_structured()
    print(f"[ETL] Structured DB: upserted {n_rows} weekly sessions.")
    n_docs = load_vectors()
    print(f"[ETL] Vector DB: ingested {n_docs} knowledge documents.")
    print("[ETL] Done.")


if __name__ == "__main__":
    run()
