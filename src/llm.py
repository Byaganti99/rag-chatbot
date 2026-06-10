"""Gemini LLM + embeddings factory (free tier)."""
from __future__ import annotations

from functools import lru_cache

from langchain_google_genai import (
    ChatGoogleGenerativeAI,
    GoogleGenerativeAIEmbeddings,
)

from src.config import (
    GEMINI_CHAT_MODEL,
    GEMINI_EMBED_MODEL,
    GOOGLE_API_KEY,
    require_api_key,
)


@lru_cache(maxsize=1)
def get_llm() -> ChatGoogleGenerativeAI:
    require_api_key()
    return ChatGoogleGenerativeAI(
        model=GEMINI_CHAT_MODEL,
        google_api_key=GOOGLE_API_KEY,
        temperature=0.1,
    )


@lru_cache(maxsize=1)
def get_embeddings() -> GoogleGenerativeAIEmbeddings:
    require_api_key()
    return GoogleGenerativeAIEmbeddings(
        model=GEMINI_EMBED_MODEL,
        google_api_key=GOOGLE_API_KEY,
    )
