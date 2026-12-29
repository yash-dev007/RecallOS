"""Learning sessions (Brain Test), memory engine, knowledge graph, dashboard."""

from __future__ import annotations

import re
import time
import uuid
from collections import Counter, defaultdict
from datetime import UTC, datetime
from itertools import combinations
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import get_db
from app.models import (
    AiUsageEvent,
    Book,
    BookChapter,
    Concept,
    ConceptRelationship,
    ConceptSource,
    DocumentChunk,
    LearningAnswer,
    LearningQuestion,
    LearningSession,
    Profile,
    QuestionConcept,
    ReadingProgress,
    ReadingSession,
    RevisionHistory,
    RevisionSchedule,
)
from app.routes.books import owned_book
from app.schemas import AnswerSubmit, LearningSessionCreate, MemoryReviewRequest, RelationshipPatch
from app.services.learning.engine import (
    RUBRIC,
    evaluate_answer,
    generate_follow_up,
    generate_questions,
)
from app.services.learning.study import (
    clean_text,
    evidence_candidates,
    grounded_questions,
    library_matches,
    recover_excerpt,
    study_cards,
)
from app.services.memory.sm2 import MemoryState, quality_from_score, review
from app.services.sarvam.client import SarvamUnavailable, usage_event
from app.services.serializers import (
    question_out,
    revision_out,
    session_out,
)

router = APIRouter(tags=["learning", "memory", "knowledge", "dashboard"])
MAX_FOLLOW_UPS = 2


# ------------------------------------------------------------------ concepts


def get_or_create_concept(
    db: Session, user_id: str, book_id: str, name: str, summary: str
) -> Concept:
    name = name.strip()[:300]
    normalized = f"{book_id}:{name.lower()}"[:300]
    concept = db.scalar(
        select(Concept).where(Concept.user_id == user_id, Concept.normalized_name == normalized)
    )
    if concept is None:
        from app.services.retrieval.embeddings import embed

        concept = Concept(
            user_id=user_id,
            name=name.strip(),
            normalized_name=normalized,
            summary=summary,
            embedding=embed(name),
        )
        db.add(concept)
        db.flush()
    elif summary and not concept.summary:
        concept.summary = summary
    return concept


def apply_review(
    db: Session,
    user_id: str,
    concept: Concept,
    score: float,
    source: str,
    expected_version: int | None = None,
) -> RevisionSchedule:
    """SM-2 update inside the caller's transaction (spec §9)."""
    # Lock the concept even when its first schedule has not been created yet.
    # This serializes creation and version checks across API processes on both databases.
    locked = db.scalar(
        update(Concept)
        .where(Concept.id == concept.id, Concept.user_id == user_id)
        .values(id=Concept.id)
        .returning(Concept.id)
    )
    if locked is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Concept not found")
    schedule = db.scalar(
        select(RevisionSchedule)
        .where(RevisionSchedule.user_id == user_id, RevisionSchedule.concept_id == concept.id)
        .execution_options(populate_existing=True)
    )
    now = datetime.now(UTC)
    if schedule is None:
        result = review(MemoryState(), score, now)
        schedule = RevisionSchedule(
            user_id=user_id,
            concept_id=concept.id,
            repetitions=result.repetitions,
            ease_factor=result.ease_factor,
            interval_days=result.interval_days,
            lapses=result.lapses,
            last_quality=result.quality,
            last_review_at=now,
            next_review_at=result.next_review_at,
        )
        db.add(schedule)
        db.flush()
    else:
        if expected_version is not None and expected_version != schedule.version:
            raise HTTPException(status.HTTP_409_CONFLICT, "Schedule changed since it was loaded")
        result = review(
            MemoryState(
                repetitions=schedule.repetitions,
                ease_factor=schedule.ease_factor,
                interval_days=schedule.interval_days,
                lapses=schedule.lapses,
            ),
            score,
            now,
        )
        schedule.repetitions = result.repetitions
        schedule.ease_factor = result.ease_factor
        schedule.interval_days = result.interval_days
        schedule.lapses = result.lapses
        schedule.last_quality = result.quality
        schedule.last_review_at = now
        schedule.next_review_at = result.next_review_at
        schedule.version += 1
    db.add(
        RevisionHistory(
            schedule_id=schedule.id,
            user_id=user_id,
            concept_id=concept.id,
            score=score,
            quality=result.quality,
            interval_days=result.interval_days,
            next_review_at=result.next_review_at,
            source=source,
        )
    )
    return schedule


# ------------------------------------------------------------- learning flow


@router.post("/learning/sessions", status_code=status.HTTP_201_CREATED)
def create_learning_session(
    body: LearningSessionCreate,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    book = owned_book(db, user, body.book_id)
    if body.chapter_id:
        chapter = db.get(BookChapter, body.chapter_id)
        if chapter is None or chapter.book_id != book.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Chapter not found")
    stmt = select(DocumentChunk).where(
        DocumentChunk.book_id == book.id, DocumentChunk.owner_id == user.id
    )
    if body.chapter_id:
        stmt = stmt.where(DocumentChunk.chapter_id == body.chapter_id)
    # Sample throughout the selected chapter or book within the existing context
    # budget, selecting the stride positions in SQL (row_number) instead of
    # loading every chunk id of a large book into memory.
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    if total > 12:
        positions = [int((i + 0.5) * total / 12) + 1 for i in range(12)]
        rn = func.row_number().over(order_by=DocumentChunk.ordinal).label("rn")
        ranked = stmt.with_only_columns(DocumentChunk.id, rn).subquery()
        ids = list(
            db.scalars(select(ranked.c.id).where(ranked.c.rn.in_(positions)).order_by(ranked.c.rn))
        )
        chunks = list(
            db.scalars(stmt.where(DocumentChunk.id.in_(ids)).order_by(DocumentChunk.ordinal))
        )
    else:
        chunks = list(db.scalars(stmt.order_by(DocumentChunk.ordinal)))
    if not chunks:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "No extracted text yet — wait for processing or upload a text-based PDF",
        )

    context = "\n\n".join(f"[page {c.page_start}] {clean_text(c.text)}" for c in chunks)
    started = time.monotonic()
    try:
        candidates = evidence_candidates(chunks)
        generated = generate_questions(
            context,
            body.question_count,
            candidates=[sentence for _chunk, sentence in candidates],
        )
        grounded = grounded_questions(
            generated.questions, chunks, candidates=candidates
        )[: body.question_count]
        if not grounded:
            raise SarvamUnavailable(
                "No questions could be matched to the text. Try another chapter."
            )
    except SarvamUnavailable as exc:
        db.add(AiUsageEvent(user_id=user.id, **usage_event("questions", False, started)))
        db.commit()
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "Could not generate questions for this material. Try another chapter or retry.",
        ) from exc
    db.add(AiUsageEvent(user_id=user.id, **usage_event("questions", True, started)))

    from app.core.config import get_settings

    session = LearningSession(
        id=str(uuid.uuid4()),
        user_id=user.id,
        book_id=book.id,
        chapter_id=body.chapter_id,
        question_count=len(grounded),
    )
    db.add(session)
    db.flush()  # questions reference this session; one flush up front orders the rest

    # Prefetch existing concepts/sources in two queries instead of a
    # SELECT + flush per question (autoflush is off, so new rows get explicit
    # ids and everything lands in the single commit below).
    from app.services.retrieval.embeddings import embed

    normalized_names = [
        f"{book.id}:{gq.prompt.strip()[:300].lower()}"[:300] for gq, _chunk in grounded
    ]
    concepts_by_norm = {
        c.normalized_name: c
        for c in db.scalars(
            select(Concept).where(
                Concept.user_id == user.id,
                Concept.normalized_name.in_(normalized_names),
            )
        )
    }
    existing_sources = (
        set(
            db.execute(
                select(ConceptSource.concept_id, ConceptSource.chunk_id).where(
                    ConceptSource.concept_id.in_([c.id for c in concepts_by_norm.values()]),
                    ConceptSource.chunk_id.in_([chunk.id for _gq, chunk in grounded]),
                )
            )
        )
        if concepts_by_norm
        else set()
    )

    questions: list[LearningQuestion] = []
    for (gq, source_chunk), normalized in zip(grounded, normalized_names, strict=True):
        summary = ", ".join(gq.expected_concepts) or gq.evidence
        concept = concepts_by_norm.get(normalized)
        if concept is None:
            concept = Concept(
                id=str(uuid.uuid4()),
                user_id=user.id,
                name=gq.prompt.strip()[:300],
                normalized_name=normalized,
                summary=summary,
                embedding=embed(gq.prompt.strip()[:300]),
            )
            db.add(concept)
            concepts_by_norm[normalized] = concept
        elif summary and not concept.summary:
            concept.summary = summary
        if (concept.id, source_chunk.id) not in existing_sources:
            db.add(
                ConceptSource(
                    concept_id=concept.id,
                    book_id=book.id,
                    chunk_id=source_chunk.id,
                    evidence=gq.evidence,
                )
            )
            existing_sources.add((concept.id, source_chunk.id))
        question = LearningQuestion(
            id=str(uuid.uuid4()),
            session_id=session.id,
            book_id=book.id,
            chapter_id=body.chapter_id,
            prompt=gq.prompt,
            question_type=gq.question_type,
            expected_concepts=gq.expected_concepts,
            concept_ids=[concept.id],
            rubric={**RUBRIC, "evidence": gq.evidence},
            source_refs=[source_chunk.page_start],
            difficulty=gq.difficulty,
            generation_model="mock"
            if get_settings().is_mock_ai
            else get_settings().sarvam_llm_model,
        )
        db.add(question)
        db.add(QuestionConcept(question_id=question.id, concept_id=concept.id))
        questions.append(question)
    db.commit()
    return session_out(session, questions)


def _session_questions(db: Session, session_id: str) -> list[LearningQuestion]:
    return list(
        db.scalars(
            select(LearningQuestion)
            .where(LearningQuestion.session_id == session_id)
            .order_by(LearningQuestion.created_at)
        )
    )


@router.get("/learning/sessions/{session_id}")
def get_learning_session(
    session_id: str,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    session = db.get(LearningSession, session_id)
    if session is None or session.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Learning session not found")
    questions = _session_questions(db, session.id)
    answers = db.scalars(
        select(LearningAnswer)
        .where(LearningAnswer.session_id == session.id)
        .order_by(LearningAnswer.created_at)
    )
    completed = {}
    parents = {}
    by_id = {q.id: q for q in questions}
    for answer in answers:
        evaluation = dict(answer.evaluation)
        question = by_id.get(answer.question_id)
        if question is None:
            continue
        if not evaluation.get("evidence") and question.generation_model != "mock":
            _, page, excerpt = recover_excerpt(db, user.id, session.book_id, question)
            if excerpt:
                evaluation.update(evidence=excerpt, source_references=[page], recovered=True)
        completed[answer.question_id] = {
            "question_id": answer.question_id,
            "text": answer.answer_text,
            "evaluation": evaluation,
        }
        follow = answer.evaluation.get("follow_up_question")
        if follow:
            parents[follow["id"]] = answer.question_id
    result = session_out(session, questions)
    for item in result["questions"]:
        item["parent_id"] = parents.get(item["id"])
    result["answers"] = list(completed.values())
    if all(q.id in completed for q in questions):
        result["status"] = "completed"
    return result


def _create_follow_up(
    db: Session, question: LearningQuestion, missing_concepts: list[str], answer_text: str
) -> dict | None:
    prior = (
        db.scalar(
            select(func.count())
            .select_from(LearningAnswer)
            .where(
                LearningAnswer.session_id == question.session_id,
                LearningAnswer.parent_question_id == question.id,
                LearningAnswer.is_follow_up.is_(True),
            )
        )
        or 0
    )
    if int(prior) >= MAX_FOLLOW_UPS:
        return None
    try:
        follow = generate_follow_up(question.prompt, missing_concepts, answer_text)
        follow_question = LearningQuestion(
            session_id=question.session_id,
            book_id=question.book_id,
            chapter_id=question.chapter_id,
            prompt=follow.prompt,
            question_type="explanation",
            expected_concepts=[follow.focus_concept] if follow.focus_concept else missing_concepts,
            concept_ids=question.concept_ids,
            rubric=question.rubric,
            source_refs=question.source_refs,
            prompt_version="v1",
            generation_model=question.generation_model,
        )
        db.add(follow_question)
        db.flush()
        return question_out(follow_question)
    except SarvamUnavailable:
        return None


def _schedule_revisions(
    db: Session, user_id: str, question: LearningQuestion, score: float
) -> list[dict]:
    scheduled = []
    for cid in question.concept_ids or []:
        concept = db.get(Concept, cid)
        if concept is None:
            continue
        schedule = apply_review(db, user_id, concept, score, source="brain_test")
        scheduled.append(revision_out(schedule, concept))
    return scheduled


def _answer_retry(db: Session, session_id: str, question_id: str) -> dict | None:
    existing = db.scalar(
        select(LearningAnswer)
        .where(
            LearningAnswer.session_id == session_id,
            LearningAnswer.question_id == question_id,
        )
        .order_by(LearningAnswer.created_at, LearningAnswer.id)
        .limit(1)
    )
    if existing:
        return {
            "answer_id": existing.id,
            "evaluation": existing.evaluation,
            "follow_up_question": existing.evaluation.get("follow_up_question"),
            "scheduled_revisions": [],
            "duplicate": True,
        }
    return None


@router.post("/learning/sessions/{session_id}/answers", status_code=status.HTTP_201_CREATED)
def submit_answer(
    session_id: str,
    body: AnswerSubmit,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    session = db.get(LearningSession, session_id)
    if session is None or session.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Learning session not found")
    question = db.get(LearningQuestion, body.question_id)
    if question is None or question.session_id != session.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    if retry := _answer_retry(db, session.id, question.id):
        return retry

    # Only a generated follow-up belonging to this session can reference its parent.
    parent_id = db.scalar(
        select(LearningAnswer.question_id).where(
            LearningAnswer.session_id == session.id,
            LearningAnswer.evaluation["follow_up_question"]["id"].as_string() == question.id,
        )
    )
    if body.parent_question_id and body.parent_question_id != parent_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid parent question")

    answer_text = (body.answer_text or body.transcript or "").strip()
    if not answer_text:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Answer text is required")

    started = time.monotonic()
    try:
        evaluation = evaluate_answer(
            question.prompt,
            question.expected_concepts,
            answer_text,
            requires_application=question.question_type in {"application", "scenario", "example"},
            source_pages=[int(p) for p in question.source_refs],
            evidence=question.rubric.get("evidence", ""),
        )
    except SarvamUnavailable as exc:
        db.add(AiUsageEvent(user_id=user.id, **usage_event("evaluation", False, started)))
        db.commit()
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "Could not evaluate your answer right now. Your text is kept — please retry.",
        ) from exc
    db.add(AiUsageEvent(user_id=user.id, **usage_event("evaluation", True, started)))
    eval_dict = evaluation.model_dump()
    if question.rubric.get("evidence"):
        eval_dict["evidence"] = question.rubric["evidence"]
        eval_dict["source_references"] = question.source_refs
    if body.idempotency_key:
        eval_dict["idempotency_key"] = body.idempotency_key

    follow_up_out: dict | None = None
    if (
        evaluation.next_action == "ask_follow_up"
        and evaluation.missing_concepts
        and parent_id is None
        # Overall latency budget: don't chain a second multi-call generation
        # onto an already-slow evaluation.
        and time.monotonic() - started < 60
    ):
        follow_up_out = _create_follow_up(db, question, evaluation.missing_concepts, answer_text)
        if follow_up_out is not None:
            eval_dict["follow_up_question"] = follow_up_out

    # Finish provider calls before taking a database write lock. SQLite has one
    # writer, so holding this lock during live AI would block unrelated requests.
    session = db.scalar(
        update(LearningSession)
        .where(LearningSession.id == session_id, LearningSession.user_id == user.id)
        .values(status=LearningSession.status)
        .returning(LearningSession)
        .execution_options(populate_existing=True)
    )
    if session is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Learning session not found")
    if retry := _answer_retry(db, session.id, question.id):
        # Remove any provisional follow-up and usage event from the losing request.
        db.rollback()
        return retry

    answer = LearningAnswer(
        session_id=session.id,
        question_id=question.id,
        answer_text=answer_text,
        transcript=body.transcript,
        is_follow_up=parent_id is not None,
        parent_question_id=parent_id,
        evaluation=eval_dict,
        score=evaluation.score,
    )
    db.add(answer)

    # Low-confidence evaluations must not move the schedule (spec §8.4).
    scheduled: list[dict] = []
    if evaluation.confidence != "low" and parent_id is None:
        scheduled = _schedule_revisions(db, user.id, question, evaluation.score)
    db.flush()
    if not db.scalar(
        select(LearningQuestion.id)
        .where(
            LearningQuestion.session_id == session.id,
            ~LearningQuestion.id.in_(
                select(LearningAnswer.question_id).where(LearningAnswer.session_id == session.id)
            ),
        )
        .limit(1)
    ):
        session.status = "completed"
    db.commit()
    db.refresh(answer)
    return {
        "answer_id": answer.id,
        "evaluation": eval_dict,
        "follow_up_question": follow_up_out,
        "scheduled_revisions": scheduled,
    }


@router.get("/learning/sessions")
def list_learning_sessions(
    book_id: str | None = None,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    # Count distinct questions so retries and old sessions have accurate progress.
    total = func.count(LearningQuestion.id.distinct())
    answered = func.count(LearningAnswer.question_id.distinct())
    query = (
        select(LearningSession, Book.title, total, answered)
        .join(Book, Book.id == LearningSession.book_id)
        .join(LearningQuestion, LearningQuestion.session_id == LearningSession.id)
        .outerjoin(LearningAnswer, LearningAnswer.question_id == LearningQuestion.id)
        .where(LearningSession.user_id == user.id, Book.owner_id == user.id)
        .group_by(LearningSession.id, Book.title)
        .order_by(LearningSession.created_at.desc())
    )
    # Keep all resumable tests available for the selected book.
    sessions = db.execute(
        query.where(LearningSession.book_id == book_id) if book_id else query.limit(20)
    )
    return [
        {
            "id": s.id,
            "book_id": s.book_id,
            "chapter_id": s.chapter_id,
            "status": "completed" if done == count else s.status,
            "title": title,
            "answered": done,
            "total": count,
            "created_at": s.created_at.isoformat() if s.created_at else None,
        }
        for s, title, count, done in sessions
    ]


# -------------------------------------------------------------------- memory


@router.get("/memory/due")
def due_concepts(
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    now = datetime.now(UTC)
    rows = list(
        db.execute(
            select(RevisionSchedule, Concept)
            .outerjoin(Concept, Concept.id == RevisionSchedule.concept_id)
            .where(RevisionSchedule.user_id == user.id)
            .order_by(RevisionSchedule.next_review_at)
        )
    )
    cards = study_cards(db, user.id, [row.concept_id for row, _concept in rows])
    overdue, due_today, upcoming = [], [], []
    for row, concept in rows:
        nxt = row.next_review_at
        if nxt.tzinfo is None:
            nxt = nxt.replace(tzinfo=UTC)
        item = revision_out(row, concept)
        item["concept"] = cards.get(row.concept_id, item["concept"])
        if nxt <= now:
            (
                overdue if row.last_quality is not None and row.last_quality < 3 else due_today
            ).append(item)
        else:
            upcoming.append(item)

    # Older tests scheduled one entry per grading term. Show a question once per group.
    def distinct(items):
        seen = set()
        for item in items:
            card = item["concept"]
            key = (card.get("book_id"), card.get("page"), card.get("name"))
            if key not in seen:
                seen.add(key)
                yield item

    challenge = list(distinct(overdue + due_today))[:5]
    upcoming = list(distinct(upcoming))
    return {"due": overdue + due_today, "upcoming": upcoming[:10], "daily_challenge": challenge}


@router.post("/memory/review")
def manual_review(
    body: MemoryReviewRequest,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    concept = db.get(Concept, body.concept_id)
    if concept is None or concept.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Concept not found")
    if quality_from_score(body.score) < 3 and body.source == "manual":
        # User-confirmed rating: allow it, SM-2 lapse handling applies.
        pass
    schedule = apply_review(db, user.id, concept, body.score, body.source, body.expected_version)
    db.commit()
    return revision_out(schedule, concept)


@router.get("/memory/history")
def memory_history(
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = list(
        db.scalars(
            select(RevisionHistory)
            .where(RevisionHistory.user_id == user.id)
            .order_by(RevisionHistory.created_at.desc())
            .limit(100)
        )
    )
    cards = study_cards(db, user.id, list({r.concept_id for r in rows}))
    out = []
    for r in rows:
        out.append(
            {
                "id": r.id,
                "concept": cards.get(
                    r.concept_id, {"id": r.concept_id, "name": "Review the original passage"}
                ),
                "score": r.score,
                "quality": r.quality,
                "interval_days": r.interval_days,
                "next_review_at": r.next_review_at.isoformat() if r.next_review_at else None,
                "source": r.source,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
        )
    return out


@router.get("/memory/concepts")
def list_concepts(
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    return list(study_cards(db, user.id).values())


# ----------------------------------------------------------------- knowledge


_FILLER = {
    "the",
    "for",
    "was",
    "not",
    "all",
    "you",
    "but",
    "had",
    "and",
    "his",
    "her",
    "who",
    "has",
    "did",
    "she",
    "how",
    "our",
    "are",
    "him",
    "its",
    "man",
    "ought",
    "other",
    "people",
    "young",
    "ten",
    "minutes",
    "called",
    "voice",
    "after",
    "again",
    "about",
    "before",
    "being",
    "never",
    "such",
    "there",
    "their",
    "then",
    "these",
    "they",
    "this",
    "those",
    "that",
    "were",
    "with",
    "what",
    "which",
    "would",
    "when",
    "could",
    "should",
    "nothing",
    "thought",
    "little",
    "might",
    "seemed",
    "think",
    "herself",
    "himself",
    "something",
    "another",
    "without",
    "towards",
    "where",
    "instead",
    "under",
    "though",
    "every",
    "into",
    "next",
    "said",
}


def link_words(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]+", text.lower())


def link_terms(text: str) -> set[str]:
    return {word for word in link_words(text) if len(word) >= 3 and word not in _FILLER}


def link_evidence(a: dict, b: dict) -> dict:
    left, right = a["evidence"], b["evidence"]
    if not left or not right or left == right:
        return {}
    common = link_terms(left) & link_terms(right)
    if a["book_id"] == b["book_id"] and a["page"] == b["page"] and len(common) >= 4:
        return {}  # overlapping excerpts of the same passage
    words = link_words(left)
    left_lower, right_lower = left.lower(), right.lower()
    for length in (3, 2):
        for i in range(len(words) - length + 1):
            terms = words[i : i + length]
            phrase = " ".join(terms)
            if (
                set(terms) <= common
                and len(phrase) >= 10
                and phrase in left_lower
                and phrase in right_lower
            ):
                return {"terms": terms, "phrase": phrase}
    names = sorted(
        w
        for w in common
        if len(w) >= 5
        and all(re.search(rf"\b{re.escape(w.title())}\b", text) for text in (left, right))
    )
    if len(names) >= 2:
        return {"terms": names}
    return {}


def verified_evidence(rel: ConceptRelationship, cards: dict) -> dict:
    """Revalidate similarity-only links without changing stored acceptance decisions."""
    a = cards.get(rel.from_concept_id)
    b = cards.get(rel.to_concept_id)
    if not a or not b:
        return {}
    proof = link_evidence(a, b)
    if "similarity" in rel.evidence and "terms" not in rel.evidence:
        return proof
    if (
        proof
        and proof["terms"] == rel.evidence.get("terms")
        and proof.get("phrase") == rel.evidence.get("phrase")
    ):
        return rel.evidence
    return {}


def valid_link(rel: ConceptRelationship, cards: dict) -> bool:
    return bool(verified_evidence(rel, cards))


@router.get("/knowledge-graph")
def knowledge_graph(
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    cards = study_cards(db, user.id)
    schedules = {
        s.concept_id: s
        for s in db.scalars(select(RevisionSchedule).where(RevisionSchedule.user_id == user.id))
    }
    nodes = []
    for cid, card in cards.items():
        if not card["evidence"]:
            continue
        source = {k: card[k] for k in ("book_id", "book_title", "chunk_id", "page", "evidence")}
        sched = schedules.get(cid)
        nodes.append(
            {
                **card,
                "sources": [source],
                "repetitions": sched.repetitions if sched else 0,
                "next_review_at": sched.next_review_at.isoformat() if sched else None,
            }
        )
    rels = db.scalars(
        select(ConceptRelationship).where(
            ConceptRelationship.user_id == user.id,
            ConceptRelationship.status.in_(["accepted", "proposed"]),
        )
    )
    edges = [
        {
            "id": r.id,
            "source": r.from_concept_id,
            "target": r.to_concept_id,
            "relationship_type": r.relationship_type,
            "explanation": r.explanation,
            "evidence": proof,
            "status": r.status,
        }
        for r in rels
        if (proof := verified_evidence(r, cards))
    ]
    return {"nodes": nodes, "edges": edges}


def _candidate_pairs(cards: dict) -> list[tuple[str, str]]:
    index = defaultdict(list)
    seen = set()
    for cid, card in cards.items():
        text = card["evidence"]
        if card.get("library") or not text or text in seen:
            continue
        seen.add(text)
        for word in sorted(link_terms(text)):
            index[word].append(cid)
    counts = Counter()
    for ids in index.values():
        if len(ids) <= 12:
            counts.update(combinations(sorted(ids), 2))
    return [pair for pair, count in counts.most_common() if count >= 2]


def _propose_library_links(db: Session, user_id: str, existing: dict) -> list[dict]:
    created = []
    # Library matches are searchable graph entries, never graded questions or reviews.
    matched_phrases = {r.evidence.get("library_phrase") for r in existing.values()}
    for phrase, excerpts in library_matches(db, user_id):
        if phrase in matched_phrases:
            continue
        left, right = excerpts[:2]
        proof = link_evidence(left, right)
        if proof.get("phrase") != phrase.lower():
            continue
        ids = []
        for excerpt in (left, right):
            concept = get_or_create_concept(
                db, user_id, excerpt["book_id"], phrase, excerpt["evidence"]
            )
            db.add(
                ConceptSource(
                    concept_id=concept.id,
                    book_id=excerpt["book_id"],
                    chunk_id=excerpt["chunk_id"],
                    evidence=excerpt["evidence"],
                )
            )
            ids.append(concept.id)
        rel = ConceptRelationship(
            user_id=user_id,
            from_concept_id=ids[0],
            to_concept_id=ids[1],
            relationship_type="shared_phrase",
            status="proposed",
            explanation=f"Both books mention {phrase}.",
            evidence={**proof, "library_phrase": phrase},
        )
        db.add(rel)
        db.flush()
        created.append({"id": rel.id, "source": ids[0], "target": ids[1], "status": rel.status})
        if len(created) == 5:
            break
    return created


@router.post("/knowledge-graph/propose")
def propose_relationships(
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Require shared words in the evidence, never just a hash similarity."""
    cards = study_cards(db, user.id)
    pairs = _candidate_pairs(cards)
    existing = {
        tuple(sorted((rel.from_concept_id, rel.to_concept_id))): rel
        for rel in db.scalars(
            select(ConceptRelationship).where(ConceptRelationship.user_id == user.id)
        )
    }
    created = _propose_library_links(db, user.id, existing)
    for a, b in pairs:
        proof = link_evidence(cards[a], cards[b])
        if not proof:
            continue
        rel = existing.get((a, b))
        if rel and (rel.status != "proposed" or valid_link(rel, cards)):
            continue
        if not rel:
            rel = ConceptRelationship(
                user_id=user.id,
                from_concept_id=a,
                to_concept_id=b,
                relationship_type="related_to",
                status="proposed",
            )
            db.add(rel)
        rel.evidence = proof
        rel.explanation = (
            "Shared phrase · " + proof["phrase"]
            if "phrase" in proof
            else "Shared names · " + " and ".join(proof["terms"])
        )
        db.flush()
        created.append({"id": rel.id, "source": a, "target": b, "status": rel.status})
        if len(created) == 10:
            break
    db.commit()
    return {"proposed": created}


@router.patch("/knowledge-graph/relationships/{rel_id}")
def patch_relationship(
    rel_id: str,
    body: RelationshipPatch,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    rel = db.get(ConceptRelationship, rel_id)
    if rel is None or rel.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Relationship not found")
    if body.status not in {"accepted", "rejected"}:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "status must be accepted or rejected")
    if body.status == "accepted" and not valid_link(
        rel, study_cards(db, user.id, [rel.from_concept_id, rel.to_concept_id])
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "The source passages no longer support this link."
        )
    rel.status = body.status
    db.commit()
    return {"id": rel.id, "status": rel.status}


# ----------------------------------------------------------------- dashboard


def learner_zone(user: Profile):
    try:
        return ZoneInfo(user.preferences.timezone) if user.preferences else UTC
    except (ValueError, ZoneInfoNotFoundError):
        return UTC


@router.get("/dashboard/overview")
def dashboard_overview(
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    now = datetime.now(UTC)
    due = (
        db.scalar(
            select(func.count())
            .select_from(RevisionSchedule)
            .where(RevisionSchedule.user_id == user.id, RevisionSchedule.next_review_at <= now)
        )
        or 0
    )
    book_count = db.scalar(select(func.count()).select_from(Book).where(Book.owner_id == user.id))
    recent = db.execute(
        select(Book, ReadingProgress)
        .join(ReadingProgress, ReadingProgress.book_id == Book.id)
        .where(
            Book.owner_id == user.id,
            ReadingProgress.user_id == user.id,
            ReadingProgress.percent < 100,
        )
        .order_by(ReadingProgress.updated_at.desc())
        .limit(3)
    )
    continue_reading = [
        {
            "book_id": book.id,
            "title": book.title,
            "page": progress.page,
            "percent": progress.percent,
        }
        for book, progress in recent
    ]
    answers = db.execute(
        select(LearningAnswer.score, func.count().over())
        .join(LearningSession, LearningAnswer.session_id == LearningSession.id)
        .where(LearningSession.user_id == user.id)
        .order_by(LearningAnswer.created_at.desc())
        .limit(50)
    ).all()
    avg_score = (sum(a.score for a in answers) / len(answers)) if answers else None
    midnight = now.astimezone(learner_zone(user)).replace(hour=0, minute=0, second=0, microsecond=0)
    sessions_today, minutes_today = db.execute(
        select(func.count(), func.sum(ReadingSession.minutes)).where(
            ReadingSession.user_id == user.id,
            ReadingSession.started_at >= midnight.astimezone(UTC),
        )
    ).one()
    weak = []
    weak_rows = db.scalars(
        select(RevisionSchedule)
        .where(RevisionSchedule.user_id == user.id, RevisionSchedule.lapses > 0)
        .order_by(RevisionSchedule.lapses.desc())
        .limit(5)
    )
    weak_rows = list(weak_rows)
    cards = study_cards(db, user.id, [r.concept_id for r in weak_rows]) if weak_rows else {}
    for row in weak_rows:
        if row.concept_id in cards:
            card = cards[row.concept_id]
            if card.get("page") and not any(w["concept"] == card["name"] for w in weak):
                weak.append(
                    {
                        "concept": card["name"],
                        "lapses": row.lapses,
                        "book_id": card["book_id"],
                        "title": card["book_title"],
                        "page": card["page"],
                    }
                )
    return {
        "due_count": int(due),
        "continue_reading": continue_reading,
        "recent_avg_score": round(avg_score, 1) if avg_score is not None else None,
        "answers_count": answers[0][1] if answers else 0,
        "reading_sessions_today": int(sessions_today),
        "minutes_today": round(minutes_today or 0, 1),
        "goal_minutes": max(1, user.preferences.daily_goal_minutes) if user.preferences else 20,
        "weak_concepts": weak,
        "book_count": book_count,
    }


@router.get("/dashboard/reading-statistics")
def reading_statistics(
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    zone = learner_zone(user)
    is_pg = db.get_bind().dialect.name == "postgresql"
    if is_pg:
        # Aggregate in SQL (timezone-aware grouping on Postgres).
        day_expr = func.date(func.timezone(str(zone), ReadingSession.started_at))
        count, pages, total_minutes = db.execute(
            select(
                func.count(),
                func.coalesce(func.sum(ReadingSession.pages_read), 0),
                func.coalesce(func.sum(ReadingSession.minutes), 0.0),
            ).where(ReadingSession.user_id == user.id)
        ).one()
        by_day = [
            {"day": str(day), "minutes": round(minutes or 0.0, 1)}
            for day, minutes in db.execute(
                select(day_expr, func.sum(ReadingSession.minutes))
                .where(ReadingSession.user_id == user.id)
                .group_by(day_expr)
                .order_by(day_expr)
            )
        ]
        return {
            "total_minutes": round(float(total_minutes), 1),
            "total_pages": int(pages),
            "sessions": int(count),
            "by_day": by_day,
        }
    sessions = db.execute(
        select(ReadingSession.started_at, ReadingSession.minutes, ReadingSession.pages_read).where(
            ReadingSession.user_id == user.id
        )
    )
    by_day = defaultdict(float)
    count = pages = 0
    for started, minutes, turns in sessions:
        if started.tzinfo is None:
            started = started.replace(tzinfo=UTC)
        by_day[started.astimezone(zone).date().isoformat()] += minutes
        pages += turns
        count += 1
    return {
        "total_minutes": round(sum(by_day.values()), 1),
        "total_pages": pages,
        "sessions": count,
        "by_day": [{"day": d, "minutes": round(m, 1)} for d, m in sorted(by_day.items())],
    }


@router.get("/dashboard/retention-statistics")
def retention_statistics(
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    from sqlalchemy import case

    def _band(lo: float, hi: float):
        return func.coalesce(
            func.sum(
                case(((LearningAnswer.score >= lo) & (LearningAnswer.score < hi), 1), else_=0)
            ),
            0,
        )

    user_answers = LearningAnswer.session_id.in_(
        select(LearningSession.id).where(LearningSession.user_id == user.id)
    )
    total, avg, b0, b1, b2, b3, b4 = db.execute(
        select(
            func.count(),
            func.avg(LearningAnswer.score),
            _band(0, 40),
            _band(40, 60),
            _band(60, 75),
            _band(75, 90),
            _band(90, 101),
        ).where(user_answers)
    ).one()
    bands = {
        "0-39": int(b0),
        "40-59": int(b1),
        "60-74": int(b2),
        "75-89": int(b3),
        "90-100": int(b4),
    }
    history = list(
        db.scalars(
            select(RevisionHistory)
            .where(RevisionHistory.user_id == user.id)
            .order_by(RevisionHistory.created_at.desc())
            .limit(20)
        )
    )
    return {
        "answers": int(total),
        "score_bands": bands,
        "average_score": round(float(avg), 1) if total else None,
        "recent_reviews": [
            {
                "score": h.score,
                "quality": h.quality,
                "next_review_at": h.next_review_at.isoformat() if h.next_review_at else None,
                "created_at": h.created_at.isoformat() if h.created_at else None,
            }
            for h in history
        ],
    }
