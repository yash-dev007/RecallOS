"""Grounded retrieval: semantic (embedding cosine) + keyword rank fusion."""

from __future__ import annotations

import threading

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import DocumentChunk
from app.services.retrieval.embeddings import cosine, embed, tokenize
from app.services.sarvam.client import EMBEDDING_SIZE, get_sarvam_client

# Above this many keyword-matching candidates, score only those instead of
# rescanning the whole library per query. Below it, fall back to a full scan
# so semantic-only matches are never missed on small libraries.
_CANDIDATE_THRESHOLD = 200
_CANDIDATE_LIMIT = 1000

_query_cache: dict[tuple[int, str], list[float]] = {}
_query_cache_lock = threading.Lock()


def _query_vector(query: str, size: int) -> list[float]:
    """Cache query embeddings across requests (tutor reuses a default query)."""
    key = (size, query)
    with _query_cache_lock:
        hit = _query_cache.get(key)
    if hit is not None:
        return hit
    vector = (
        get_sarvam_client().embeddings([query], query=True)[0]
        if size == EMBEDDING_SIZE
        else embed(query)
    )
    with _query_cache_lock:
        if len(_query_cache) > 512:
            _query_cache.clear()
        _query_cache[key] = vector
    return vector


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

    q_terms = set(tokenize(query))
    columns = (
        DocumentChunk.id,
        DocumentChunk.text,
        DocumentChunk.embedding,
    )

    # Candidate prefilter for large libraries: keyword-matching chunks only.
    terms = list(dict.fromkeys(t for t in tokenize(query) if len(t) >= 3))[:8]
    scored_rows = None
    if terms:
        is_pg = db.get_bind().dialect.name == "postgresql"
        if is_pg:
            # ilike has no autoescape kwarg in this SQLAlchemy version; escape
            # LIKE wildcards manually (terms are tokenized words, but be safe).
            cond = or_(
                *[
                    DocumentChunk.text.ilike(
                        "%"
                        + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                        + "%",
                        escape="\\",
                    )
                    for term in terms
                ]
            )
        else:
            cond = or_(*[DocumentChunk.text.contains(term, autoescape=True) for term in terms])
        candidate_rows = list(
            db.execute(
                stmt.with_only_columns(*columns)
                .where(cond)
                .order_by(DocumentChunk.ordinal)
                .limit(_CANDIDATE_LIMIT)
            )
        )
        if len(candidate_rows) >= _CANDIDATE_THRESHOLD:
            scored_rows = candidate_rows
    if scored_rows is None:
        scored_rows = list(db.execute(stmt.with_only_columns(*columns)))
    if not scored_rows:
        return []

    # Legacy local vectors and hosted vectors occupy different search spaces.
    queries: dict[int, list[float]] = {}
    scored: list[tuple[float, str]] = []
    for chunk_id, text, stored in scored_rows:
        vector = stored or []
        if settings.is_mock_ai and len(vector) == EMBEDDING_SIZE:
            vector = embed(text)
        size = len(vector)
        if size not in queries:
            queries[size] = _query_vector(query, size)
        sem = cosine(queries[size], vector)
        kw = len(q_terms & set(tokenize(text))) / max(1, len(q_terms))
        scored.append((0.7 * sem + 0.3 * kw, chunk_id))
    scored.sort(key=lambda item: -item[0])

    # Load full entities only for the returned top-k.
    top_ids = [chunk_id for _score, chunk_id in scored[:k]]
    if not top_ids:
        return []
    by_id = {
        chunk.id: chunk
        for chunk in db.scalars(select(DocumentChunk).where(DocumentChunk.id.in_(top_ids)))
    }
    return [by_id[chunk_id] for chunk_id in top_ids if chunk_id in by_id]
