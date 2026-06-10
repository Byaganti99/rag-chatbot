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
    state = ask(question)
    print(f"\nQ: {question}")
    print(f"[intent: {state.get('intent')}]")
    if state.get("sql"):
        print(f"[sql: {state['sql']}]")
    if state.get("error"):
        print(f"[error: {state['error']}]")
    print(f"\nA: {state.get('answer')}\n")


if __name__ == "__main__":
    main()
