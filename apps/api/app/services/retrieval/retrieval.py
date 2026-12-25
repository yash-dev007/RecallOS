"""Grounded retrieval: semantic (embedding cosine) + keyword rank fusion."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import DocumentChunk
from app.services.retrieval.embeddings import cosine, embed, tokenize
from app.services.sarvam.client import EMBEDDING_SIZE, get_sarvam_client


def retrieve(
    db: Session,
    user_id: str,
    query: str,
    book_id: str | None = None,
    chapter_id: str | None = None,
    top_k: int | None = None,
) -> list[DocumentChunk]:
    settings = get_settings()
    k = top_k or settings.retrieve_top_k
    stmt = select(DocumentChunk).where(DocumentChunk.owner_id == user_id)
    if book_id:
        stmt = stmt.where(DocumentChunk.book_id == book_id)
    if chapter_id:
        stmt = stmt.where(DocumentChunk.chapter_id == chapter_id)
    chunks = list(db.scalars(stmt))
    if not chunks:
        return []

    # Legacy local vectors and hosted vectors occupy different search spaces.
    queries: dict[int, list[float]] = {}
    q_terms = set(tokenize(query))
    scored: list[tuple[float, DocumentChunk]] = []
    for chunk in chunks:
        vector = chunk.embedding or []
        if settings.is_mock_ai and len(vector) == EMBEDDING_SIZE:
            vector = embed(chunk.text)
        size = len(vector)
        if size not in queries:
            queries[size] = (
                get_sarvam_client().embeddings([query], query=True)[0]
                if size == EMBEDDING_SIZE
                else embed(query)
            )
        sem = cosine(queries[size], vector)
        terms = set(tokenize(chunk.text))
        kw = len(q_terms & terms) / max(1, len(q_terms))
        scored.append((0.7 * sem + 0.3 * kw, chunk))
    scored.sort(key=lambda item: -item[0])
    return [c for _s, c in scored[:k]]
