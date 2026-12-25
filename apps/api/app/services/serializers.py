from __future__ import annotations

from typing import Any

from app.models import (
    Book,
    BookChapter,
    Concept,
    LearningQuestion,
    LearningSession,
    RevisionSchedule,
)


def book_out(book: Book) -> dict[str, Any]:
    return {
        "id": book.id,
        "title": book.title,
        "author": book.author,
        "category": book.category,
        "language": book.language,
        "status": book.status,
        "error_message": book.error_message,
        "page_count": book.page_count,
        "word_count": book.word_count,
        "created_at": book.created_at.isoformat() if book.created_at else None,
    }


def chapter_out(ch: BookChapter) -> dict[str, Any]:
    return {
        "id": ch.id,
        "title": ch.title,
        "ordinal": ch.ordinal,
        "start_page": ch.start_page,
        "end_page": ch.end_page,
    }


def concept_out(c: Concept) -> dict[str, Any]:
    return {"id": c.id, "name": c.name, "summary": c.summary}


def question_out(q: LearningQuestion, include_expected: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": q.id,
        "session_id": q.session_id,
        "prompt": q.prompt,
        "question_type": q.question_type,
        "difficulty": q.difficulty,
        "source_references": q.source_refs,
    }
    if include_expected:
        out["expected_concepts"] = q.expected_concepts
        out["concept_ids"] = q.concept_ids
    return out


def session_out(s: LearningSession, questions: list[LearningQuestion]) -> dict[str, Any]:
    return {
        "id": s.id,
        "book_id": s.book_id,
        "chapter_id": s.chapter_id,
        "status": s.status,
        "question_count": s.question_count,
        "questions": [question_out(q) for q in questions],
    }


def revision_out(r: RevisionSchedule, concept: Concept | None = None) -> dict[str, Any]:
    return {
        "id": r.id,
        "concept_id": r.concept_id,
        "concept": concept_out(concept) if concept else {"id": r.concept_id},
        "repetitions": r.repetitions,
        "ease_factor": r.ease_factor,
        "interval_days": r.interval_days,
        "lapses": r.lapses,
        "last_quality": r.last_quality,
        "next_review_at": r.next_review_at.isoformat() if r.next_review_at else None,
        "last_review_at": r.last_review_at.isoformat() if r.last_review_at else None,
        "version": r.version,
    }
