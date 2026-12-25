"""Present legacy keyword schedules with context without replacing their review IDs."""

import re
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Book,
    Concept,
    ConceptSource,
    DocumentChunk,
    LearningQuestion,
    QuestionConcept,
)
from app.services.learning.engine import GeneratedQuestion, passages


def clean_text(text: str) -> str:
    text = re.sub(r"(?<=\w)[\u00ad-]\s+(?=[a-z])", "", text)
    return " ".join(text.replace("\u00ad", "").split())


def grounded_questions(questions: list[GeneratedQuestion], chunks: list[DocumentChunk]):
    """Resolve a page from the supplied text, never from a generated page number alone."""
    sources = [(chunk, clean_text(chunk.text)) for chunk in chunks]
    seen = set()
    matched = []
    for q in questions:
        quote = clean_text(q.evidence).strip(' "')
        if len(quote) < 24 or len(quote) > 650 or q.prompt.casefold() in seen:
            continue
        if re.search(r"newsletter|subscribe|free ebooks|https?://", quote, re.IGNORECASE):
            continue
        # Match continuous words, tolerating PDF punctuation and curly quotes.
        words = re.findall(r"[\w\u0900-\u097f]+", quote)
        if len(words) < 5 or not q.prompt.strip() or not q.expected_concepts:
            continue
        # Only typographic quotation marks, whitespace and terminal punctuation can vary.
        quote = quote.strip("‘’“”.,!? ")
        straight = str.maketrans("‘’“”", "''\"\"")
        pattern = re.compile(
            r"(?<!\w)" + re.escape(quote.translate(straight)) + r"(?!\w)", re.IGNORECASE
        )
        candidates = [
            (c, text, match)
            for c, text in sources
            if (match := pattern.search(text.translate(straight)))
        ]
        if not candidates:
            continue
        chunk, text, match = next(
            (item for item in candidates if item[0].page_start in q.source_references),
            candidates[0],
        )
        q.evidence = text[match.start() : match.end()]
        seen.add(q.prompt.casefold())
        matched.append((q, chunk))
    return matched


def recover_excerpt(db: Session, user_id: str, book_id: str, q: LearningQuestion):
    """Old quizzes only saved a page guess. Locate the actual answer terms nearby."""
    pages = {p + delta for p in q.source_refs for delta in (-1, 0, 1)}
    best = (0, None, None, "")
    for chunk in db.scalars(
        select(DocumentChunk)
        .where(
            DocumentChunk.owner_id == user_id,
            DocumentChunk.book_id == book_id,
            DocumentChunk.page_start.in_(pages),
        )
        .order_by(DocumentChunk.ordinal)
    ):
        text = clean_text(chunk.text)
        matches = []
        for term in q.expected_concepts:
            if not term.strip():
                continue
            match = re.search(re.escape(term.strip()), text, re.IGNORECASE)
            if match:
                matches.append(match)
        if not matches:
            continue
        score = sum(len(m.group()) for m in matches) + (chunk.page_start in q.source_refs)
        if score > best[0]:
            start = min(m.start() for m in matches)
            end = max(m.end() for m in matches)
            left = max(0, text.rfind(" ", 0, max(0, start - 85)) + 1)
            header = re.match(
                r"^.{0,70}?(?:Free eBooks at Planet eBook\.com|\s\d{1,4}) ", text, re.IGNORECASE
            )
            if header and header.end() <= start:
                left = max(left, header.end())
            right = text.find(" ", end + 80)
            best = (score, chunk.id, chunk.page_start, text[left : right if right >= 0 else None])
    return best[1:]


def library_matches(db: Session, user_id: str):
    """Find exact repeated names in different books, independently of quiz history."""
    matches = defaultdict(dict)
    chunks = db.execute(
        select(
            DocumentChunk.id, DocumentChunk.book_id, DocumentChunk.page_start, DocumentChunk.text
        )
        .join(Book, Book.id == DocumentChunk.book_id)
        .where(Book.owner_id == user_id, DocumentChunk.owner_id == user_id, Book.status == "ready")
        .order_by(Book.title, DocumentChunk.ordinal)
    )
    for cid, bid, page, raw in chunks:
        text = clean_text(raw)
        for name in re.finditer(r"\b[A-Z][a-z]{3,} [A-Z][a-z]{3,}\b", text):
            phrase = name.group()
            if phrase in {"Creative Commons", "Good Lord", "Good Heaven"}:
                continue
            left = max(text.rfind(end, 0, name.start()) for end in ".!?")
            right = re.search(r"[.!?]", text[name.end() :])
            if left < 0 or not right:
                continue
            quote = text[left + 1 : name.end() + right.end()].strip()
            if not 45 <= len(quote) <= 260 or re.search(
                r"ebook|license|copyright|https?://", quote, re.IGNORECASE
            ):
                continue
            matches[phrase].setdefault(
                bid, {"book_id": bid, "chunk_id": cid, "page": page, "evidence": quote}
            )
    for phrase, books in sorted(matches.items(), key=lambda item: (-len(item[1]), item[0])):
        if len(books) >= 2:
            yield phrase, list(books.values())


def legacy_recall(name: str, candidates: list[str]) -> tuple[str, str] | None:
    term = re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.IGNORECASE)
    lines = [line for line in candidates if term.search(line)]
    if not lines:
        return None
    line = min(lines, key=lambda s: abs(len(s) - 100))
    return term.sub("____", line), line


def _legacy_card(
    name: str, summary: str, text: str, candidates: list[str], *, mock: bool
) -> tuple[str, str, str] | None:
    if summary and not mock and summary in clean_text(text):
        return name, summary, summary
    if summary and "____" in name:
        return name, name.replace("____", summary), ""
    if summary and not mock:
        return name, summary, ""
    recall = legacy_recall(name, candidates)
    if not recall:
        return None
    prompt, answer = recall
    return prompt, answer, answer if answer in clean_text(text) else ""


def study_cards(db: Session, user_id: str) -> dict[str, dict]:
    rows = db.execute(
        select(
            Concept.id,
            Concept.name,
            Concept.summary,
            Book.id,
            Book.title,
            DocumentChunk.id,
            DocumentChunk.page_start,
            DocumentChunk.text,
        )
        .join(ConceptSource, ConceptSource.concept_id == Concept.id)
        .join(Book, Book.id == ConceptSource.book_id)
        .join(DocumentChunk, DocumentChunk.id == ConceptSource.chunk_id)
        .where(
            Concept.user_id == user_id, Book.owner_id == user_id, DocumentChunk.book_id == Book.id
        )
        .order_by(Concept.created_at, Concept.id, ConceptSource.created_at)
    )
    questions = {}
    for cid, q in db.execute(
        select(QuestionConcept.concept_id, LearningQuestion)
        .join(LearningQuestion, LearningQuestion.id == QuestionConcept.question_id)
        .join(Concept, Concept.id == QuestionConcept.concept_id)
        .where(Concept.user_id == user_id)
        .order_by(LearningQuestion.created_at.desc())
    ):
        questions.setdefault((cid, q.book_id), q)
    recovered = {}
    cards = {}
    lines = {}
    fallback = {}
    for cid, name, summary, bid, title, chunk, page, text in rows:
        fallback.setdefault(cid, (title, bid, name))
        if cid in cards:
            continue
        if chunk not in lines:
            lines[chunk] = passages(text)
        candidates = lines[chunk]
        q = questions.get((cid, bid))
        mock = q is not None and q.generation_model == "mock"
        if q and q.rubric.get("evidence"):
            if clean_text(q.rubric["evidence"]) not in clean_text(text):
                continue
            prompt = q.prompt
            evidence = q.rubric["evidence"]
            answer = evidence if mock else ", ".join(q.expected_concepts)
        elif q and not mock:
            prompt, answer = q.prompt, ", ".join(q.expected_concepts)
            if q.id not in recovered:
                recovered[q.id] = recover_excerpt(db, user_id, bid, q)
            chunk, page, evidence = recovered[q.id]
        else:
            legacy = _legacy_card(name, summary, text, candidates, mock=mock)
            if not legacy:
                continue
            prompt, answer, evidence = legacy
        cards[cid] = {
            "id": cid,
            "name": prompt,
            "summary": answer,
            "book_title": title,
            "evidence": evidence,
            "mock": mock,
            "library": q is None and bool(summary),
            "book_id": bid,
            "page": page,
            "chunk_id": chunk,
        }
    # Keep the scheduled term visible even when its source has no usable sentence.
    for cid, (title, bid, name) in fallback.items():
        if cid not in cards:
            cards[cid] = {
                "id": cid,
                "name": f'What do you remember about "{name}"? (No matching passage)',
                "summary": "",
                "book_title": title,
                "book_id": bid,
                "page": None,
                "chunk_id": None,
                "evidence": "",
                "mock": True,
            }
    return cards
