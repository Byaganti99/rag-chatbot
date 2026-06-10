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
    """Remove ```sql ... ``` or ``` ... ``` fences the model may add."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1] if "\n" in text else text
        text = text.rsplit("```", 1)[0]
    return text.strip().strip("`").strip()


# --------------------------------------------------------------------------- #
# 1. Intent classifier
# --------------------------------------------------------------------------- #
# Status = schedule / progress questions answered from the database.
# Knowledge = "what was taught" questions answered from course material.
# A keyword check is enough here and saves an LLM call (free tier is 5 req/min).
_STATUS_WORDS = (
    "pending", "complete", "completed", "done", "finished", "schedule",
    "scheduled", "when", "this week", "today", "upcoming", "remaining",
    "left", "status", "which session", "how many",
)
_KNOWLEDGE_WORDS = ("covered", "cover", "explain", "what is", "concept", "taught", "learn", "about")


def classify_intent(state: AgentState) -> AgentState:
    q = state["question"].lower()
    if any(w in q for w in _STATUS_WORDS):
        intent = "status"
    elif any(w in q for w in _KNOWLEDGE_WORDS):
        intent = "knowledge"
    else:
        intent = "knowledge"
    return {"intent": intent}


# --------------------------------------------------------------------------- #
# 2a. Status branch -> text-to-SQL + execute
# --------------------------------------------------------------------------- #
SQL_SYSTEM = """You translate a question into a single PostgreSQL SELECT query.

{schema}

Rules:
- Output ONLY the SQL, no explanation, no markdown fences.
- SELECT statements only. Never modify data.
- Today's date is {today}. Use it for "this week", "today", "upcoming", etc.
- The 'topics' column contains comma-separated topic names for each week.
  Search inside it case-insensitively with LIKE, e.g.
  WHERE lower(topics) LIKE '%langgraph%'.
- The 'phase' column holds the track, e.g. 'Python+DSA', 'Agents', 'AWS Cloud'.
- Status values are exactly 'pending' or 'completed'."""


def query_database(state: AgentState) -> AgentState:
    llm = get_llm()
    system = SQL_SYSTEM.format(schema=SCHEMA_DESCRIPTION, today=today().isoformat())
    resp = llm.invoke(
        [SystemMessage(content=system), HumanMessage(content=state["question"])]
    )
    sql = _strip_code_fence(resp.content if isinstance(resp.content, str) else str(resp.content))
    try:
        rows = run_read_only_sql(sql)
        return {"sql": sql, "db_rows": rows}
    except Exception as exc:  # noqa: BLE001 - surface to the answer node
        return {"sql": sql, "db_rows": [], "error": f"SQL execution failed: {exc}"}


# --------------------------------------------------------------------------- #
# 2b. Knowledge branch -> vector search
# --------------------------------------------------------------------------- #
def retrieve_knowledge(state: AgentState) -> AgentState:
    docs = search(state["question"], k=4)
    context = "\n\n---\n\n".join(d.page_content for d in docs)
    return {"context": context}


# --------------------------------------------------------------------------- #
# 3. Final answer
# --------------------------------------------------------------------------- #
ANSWER_SYSTEM = """You are a helpful training-program assistant.
Answer the student's question using ONLY the provided context.
Be concise and friendly. If the context does not contain the answer, say so
plainly instead of guessing. Today's date is {today}."""


def generate_answer(state: AgentState) -> AgentState:
    llm = get_llm()

    if state.get("intent") == "status":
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
        context = "Course knowledge context:\n" + (state.get("context") or "(no context found)")

    resp = llm.invoke(
        [
            SystemMessage(content=ANSWER_SYSTEM.format(today=today().isoformat())),
            HumanMessage(content=f"Context:\n{context}\n\nQuestion: {state['question']}"),
        ]
    )
    answer = resp.content if isinstance(resp.content, str) else str(resp.content)
    return {"answer": answer.strip()}
