"""Shared state passed between LangGraph nodes."""
from __future__ import annotations

from typing import Literal, TypedDict

Intent = Literal["status", "knowledge"]


class AgentState(TypedDict, total=False):
    question: str          # the user's question (input)
    intent: Intent         # set by the classifier
    sql: str               # generated SQL (status branch)
    db_rows: list[dict]    # rows returned from the DB (status branch)
    context: str           # retrieved knowledge text (knowledge branch)
    answer: str            # final natural-language answer (output)
    error: str             # any error message captured along the way
