"""Parse daily session-completion emails into structured updates.

Each email is a plain-text file with simple 'Header: value' lines and a body.
Swap the directory walk for an IMAP/SES/S3 source later without touching the
ETL orchestrator.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from src.config import EMAILS_DIR


@dataclass
class CompletionEmail:
    completed_date: date
    topic: str
    status: str
    summary: str


def _parse_one(text: str) -> CompletionEmail | None:
    headers: dict[str, str] = {}
    body_lines: list[str] = []
    in_body = False

    for line in text.splitlines():
        if not in_body and ":" in line and not line.startswith(" "):
            key, _, value = line.partition(":")
            key = key.strip().lower()
            if key in {"date", "subject", "session topic", "status"}:
                headers[key] = value.strip()
                continue
        # First blank line after headers starts the body.
        if not in_body and line.strip() == "" and headers:
            in_body = True
            continue
        if in_body:
            body_lines.append(line)

    topic = headers.get("session topic")
    raw_date = headers.get("date")
    if not topic or not raw_date:
        return None

    summary = " ".join(l.strip() for l in body_lines if l.strip())
    # Drop greeting/sign-off noise, keep the substantive sentences.
    summary = summary.replace("Hi team,", "").replace("Regards, Training Team", "").strip()

    return CompletionEmail(
        completed_date=date.fromisoformat(raw_date),
        topic=topic,
        status=headers.get("status", "Completed").lower(),
        summary=summary,
    )


def parse_emails(emails_dir: str | None = None) -> list[CompletionEmail]:
    directory = Path(emails_dir or EMAILS_DIR)
    if not directory.exists():
        return []
    out: list[CompletionEmail] = []
    for path in sorted(directory.glob("*.txt")):
        parsed = _parse_one(path.read_text(encoding="utf-8"))
        if parsed:
            out.append(parsed)
    return out
