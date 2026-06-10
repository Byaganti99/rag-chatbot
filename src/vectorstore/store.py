"""pgvector store for training knowledge (RAG retrieval side).

Vectors live in the SAME Postgres database as the structured tables — no
separate vector service. The `vector` extension is created automatically.
"""
from __future__ import annotations

from langchain_core.documents import Document
from langchain_postgres import PGVector

from src.config import DATABASE_URL, VECTOR_COLLECTION
from src.llm import get_embeddings


def get_vectorstore() -> PGVector:
    return PGVector(
        embeddings=get_embeddings(),
        collection_name=VECTOR_COLLECTION,
        connection=DATABASE_URL,
        use_jsonb=True,
    )


def reset_collection() -> PGVector:
    """Drop and recreate the collection so ETL re-ingest is idempotent."""
    store = get_vectorstore()
    try:
        store.delete_collection()
    except Exception:
        pass
    store.create_collection()
    return store


def add_documents(docs: list[Document]) -> None:
    if not docs:
        return
    get_vectorstore().add_documents(docs)


def search(query: str, k: int = 4) -> list[Document]:
    return get_vectorstore().similarity_search(query, k=k)
