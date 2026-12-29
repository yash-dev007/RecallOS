"""Present legacy keyword schedules with context without replacing their review IDs."""

import re
import unicodedata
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


_SENTENCE_SPLIT = re.compile(r"(?<=[.!?।॥])\s+")
_WORD_RE = re.compile(r"[\w\u0900-\u097f]+", re.UNICODE)
# Share of a paraphrased quote's words that must occur somewhere in the source
# chunk before the chunk is accepted as its grounding.
_PARAPHRASE_OVERLAP = 0.6
_CANDIDATE_LIMIT = 40


def evidence_candidates(chunks: list[DocumentChunk]) -> list[tuple[DocumentChunk, str]]:
    """Verbatim sentences offered to the question generator as numbered quotes.

    The model picks a candidate by index, so evidence stays exact in every
    language even when the model would paraphrase a free-form quote.
    """
    candidates: list[tuple[DocumentChunk, str]] = []
    for chunk in chunks:
        for sentence in _SENTENCE_SPLIT.split(clean_text(chunk.text)):
            sentence = sentence.strip()
            word_count = len(sentence.split())
            if 8 <= word_count <= 45 and 40 <= len(sentence) <= 420:
                candidates.append((chunk, sentence))
    if len(candidates) > _CANDIDATE_LIMIT:
        step = len(candidates) / _CANDIDATE_LIMIT
        candidates = [candidates[int(i * step)] for i in range(_CANDIDATE_LIMIT)]
    return candidates


def _quote_words(text: str) -> set[str]:
    normalized = unicodedata.normalize("NFC", text).casefold()
    return set(_WORD_RE.findall(normalized))


def _best_sentence(quote_words: set[str], text: str) -> tuple[float, str]:
    """Source sentence sharing the most words with the quote."""
    best_score, best_sentence = 0.0, ""
    for sentence in _SENTENCE_SPLIT.split(text):
        sentence = sentence.strip()
        if not sentence:
            continue
        sentence_words = _quote_words(sentence)
        if len(sentence_words) < 5:
            continue
        score = len(quote_words & sentence_words) / len(quote_words)
        if score > best_score:
            best_score, best_sentence = score, sentence
    return best_score, best_sentence


def _paraphrased_source(
    quote: str, sources: list[tuple[DocumentChunk, str]]
) -> tuple[DocumentChunk, str] | None:
    """Ground a paraphrased quote in the chunk that supports most of its words.

    Models sometimes rewrite the evidence in their own words (especially for
    Indic scripts) instead of copying it. We accept such a quote only when at
    least half of its words — including two longer content words, when present —
    occur in one source chunk, then attach the closest real sentence as the
    evidence so invented quotes stay out and citations remain genuine.
    """
    quote_words = _quote_words(quote)
    if len(quote_words) < 5:
        return None
    quote_content = {w for w in quote_words if len(w) >= 4}
    min_content = min(2, len(quote_content))
    best: tuple[float, float, DocumentChunk, str] | None = None
    for chunk, text in sources:
        chunk_words = _quote_words(text)
        shared = quote_words & chunk_words
        coverage = len(shared) / len(quote_words)
        if coverage < _PARAPHRASE_OVERLAP or len(shared & quote_content) < min_content:
            continue
        sentence_score, sentence = _best_sentence(quote_words, text)
        if not sentence:
            continue
        candidate = (coverage, sentence_score, chunk, sentence)
        if best is None or candidate[:2] > best[:2]:
            best = candidate
    if best is None:
        return None
    return best[2], best[3]


def grounded_questions(
    questions: list[GeneratedQuestion],
    chunks: list[DocumentChunk],
    candidates: list[tuple[DocumentChunk, str]] | None = None,
):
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
        # Preferred path: the generator cited one of the numbered verbatim
        # candidates, so take that exact source sentence and its chunk.
        index = q.evidence_index
        if candidates and isinstance(index, int) and 1 <= index <= len(candidates):
            chunk, sentence = candidates[index - 1]
            q.evidence = sentence
            seen.add(q.prompt.casefold())
            matched.append((q, chunk))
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
        if candidates:
            chunk, text, match = next(
                (item for item in candidates if item[0].page_start in q.source_references),
                candidates[0],
            )
            q.evidence = text[match.start() : match.end()]
        else:
            # Paraphrased evidence: replace it with the real source sentence so
            # the question still cites the book instead of being discarded.
            grounded = _paraphrased_source(quote, sources)
            if grounded is None:
                continue
            chunk, q.evidence = grounded
        seen.add(q.prompt.casefold())
        matched.append((q, chunk))
    return matched


def _best_excerpt(rows, q: LearningQuestion):
    """Best (chunk_id, page, excerpt) for one question over pre-fetched rows."""
    best = (0, None, None, "")
    for chunk_id, page_start, raw in rows:
        text = clean_text(raw)
        matches = []
        for term in q.expected_concepts:
            if not term.strip():
                continue
            match = re.search(re.escape(term.strip()), text, re.IGNORECASE)
            if match:
                matches.append(match)
        if not matches:
            continue
        score = sum(len(m.group()) for m in matches) + (page_start in q.source_refs)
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
            best = (score, chunk_id, page_start, text[left : right if right >= 0 else None])
    return best[1:]


def recover_excerpts(db: Session, user_id: str, book_id: str, questions: list[LearningQuestion]):
    """Batched recover_excerpt: one chunk query per book for many questions."""
    pages = {p + delta for q in questions for p in q.source_refs for delta in (-1, 0, 1)}
    rows = list(
        db.execute(
            select(DocumentChunk.id, DocumentChunk.page_start, DocumentChunk.text)
            .where(
                DocumentChunk.owner_id == user_id,
                DocumentChunk.book_id == book_id,
                DocumentChunk.page_start.in_(pages),
            )
            .order_by(DocumentChunk.ordinal)
        )
    )
    return {q.id: _best_excerpt(rows, q) for q in questions}


def recover_excerpt(db: Session, user_id: str, book_id: str, q: LearningQuestion):
    """Old quizzes only saved a page guess. Locate the actual answer terms nearby."""
    return recover_excerpts(db, user_id, book_id, [q])[q.id]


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
    yielded = set()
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
            books = matches[phrase]
            books.setdefault(
                bid, {"book_id": bid, "chunk_id": cid, "page": page, "evidence": quote}
            )
            # Yield lazily once the phrase spans two books, so a caller that
            # stops after a few proposals doesn't pay for a full-library scan.
            if len(books) >= 2 and phrase not in yielded:
                yielded.add(phrase)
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


def study_cards(db: Session, user_id: str, concept_ids: list[str] | None = None) -> dict[str, dict]:
    """Cards for all the user's concepts, or only `concept_ids` when the caller
    needs just a few (dashboard/history/patch) instead of the whole library."""
    if concept_ids is not None and not concept_ids:
        return {}
    rows_stmt = (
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
    questions_stmt = (
        select(QuestionConcept.concept_id, LearningQuestion)
        .join(LearningQuestion, LearningQuestion.id == QuestionConcept.question_id)
        .join(Concept, Concept.id == QuestionConcept.concept_id)
        .where(Concept.user_id == user_id)
        .order_by(LearningQuestion.created_at.desc())
    )
    if concept_ids is not None:
        rows_stmt = rows_stmt.where(Concept.id.in_(concept_ids))
        questions_stmt = questions_stmt.where(Concept.id.in_(concept_ids))
    rows = db.execute(rows_stmt)
    questions = {}
    for cid, q in db.execute(questions_stmt):
        questions.setdefault((cid, q.book_id), q)
    # Batch excerpt recovery: one chunk query per book for all questions that
    # need it, instead of one query per distinct question.
    recovered = {}
    pending_by_book: dict[str, dict[str, LearningQuestion]] = defaultdict(dict)
    for q in questions.values():
        if q.generation_model != "mock" and not q.rubric.get("evidence"):
            pending_by_book[q.book_id][q.id] = q
    for bid, pending in pending_by_book.items():
        recovered.update(recover_excerpts(db, user_id, bid, list(pending.values())))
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
