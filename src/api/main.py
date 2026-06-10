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

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIR = ROOT / "frontend"


class ChatRequest(BaseModel):
    question: str


class ChatResponse(BaseModel):
    answer: str
    intent: str | None = None
    sql: str | None = None
    error: str | None = None


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    try:
        state = ask(req.question)
    except Exception as exc:  # noqa: BLE001 - keep the demo friendly, never 500
        msg = str(exc)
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


# Serve the React UI at "/".
@app.get("/")
def index() -> FileResponse:
    return FileResponse(str(FRONTEND_DIR / "index.html"))


if Path(FRONTEND_DIR).exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
