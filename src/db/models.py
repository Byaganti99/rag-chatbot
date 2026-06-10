"""SQLAlchemy models for the structured training database."""
from __future__ import annotations

from datetime import date

from sqlalchemy import Date, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Session(Base):
    """One training week (one row per week in the 12-week schedule)."""

    __tablename__ = "sessions"
    __table_args__ = (UniqueConstraint("week", name="uq_session_week"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    week: Mapped[str] = mapped_column(String(10), nullable=False)
    phase: Mapped[str] = mapped_column(String(100), nullable=False, default="General")
    topics: Mapped[str] = mapped_column(Text, nullable=False)
    deliverable: Mapped[str] = mapped_column(Text, nullable=True)

    # Updated by the ETL from completion emails.
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    completed_date: Mapped[date] = mapped_column(Date, nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=True)

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"<Session {self.week!r} {self.phase!r} {self.status}>"
