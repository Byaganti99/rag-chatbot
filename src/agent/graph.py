"""Assemble the LangGraph workflow.

    Student Question
          |
    classify_intent
       /        \\
  status      knowledge
     |             |
query_database  retrieve_knowledge
       \\        /
     generate_answer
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
    return "query_database" if state.get("intent") == "status" else "retrieve_knowledge"


def build_graph():
    g = StateGraph(AgentState)
    g.add_node("classify_intent", classify_intent)
    g.add_node("query_database", query_database)
    g.add_node("retrieve_knowledge", retrieve_knowledge)
    g.add_node("generate_answer", generate_answer)

    g.add_edge(START, "classify_intent")
    g.add_conditional_edges(
        "classify_intent",
        _route,
        {"query_database": "query_database", "retrieve_knowledge": "retrieve_knowledge"},
    )
    g.add_edge("query_database", "generate_answer")
    g.add_edge("retrieve_knowledge", "generate_answer")
    g.add_edge("generate_answer", END)
    return g.compile()


@lru_cache(maxsize=1)
def get_agent():
    return build_graph()


def ask(question: str) -> dict:
    """Run the full graph for one question and return the final state."""
    agent = get_agent()
    result = agent.invoke({"question": question})
    return result
