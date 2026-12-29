"""Validate PDFs locally, then use Vision in live mode or local text for mock demos."""

from __future__ import annotations

import hashlib
import logging
import re
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Book, BookChapter, BookPage, DocumentChunk, ProcessingJob
from app.services.retrieval.embeddings import passage_vectors

logger = logging.getLogger(__name__)

_VISION_BATCH_PAGES = 20
_VISION_WORKERS = 4
# Pages with at least this much embedded text skip Vision OCR (same threshold
# the needs_ocr flag uses); only blank/scanned-looking pages are sent there.
_MIN_LOCAL_TEXT_CHARS = 40

_CHAPTER_RE = re.compile(
    r"^\s*(chapter\s+\d+|part\s+\d+|section\s+\d+)\b.*$", re.IGNORECASE | re.MULTILINE
)


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class ExtractedDoc:
    title: str
    author: str
    page_count: int
    pages: list[tuple[int, str]]  # (page_number 1-based, text)
    toc: list[tuple[int, str, int]]  # (level, title, page 1-based)


def extract_pdf(path: Path, language: str = "en-IN", on_progress=None) -> ExtractedDoc:
    """Extract page text. In live mode pages with an embedded text layer are
    read locally (seconds); only blank/scanned-looking pages go to Sarvam
    Vision, in parallel batches. `on_progress(pages_done)` fires as batches
    complete so a long book shows movement instead of a frozen spinner."""
    import pymupdf as fitz

    settings = get_settings()
    with fitz.open(path) as doc:
        if doc.needs_pass:
            raise ValueError("This PDF is encrypted. Please upload an unencrypted copy.")
        if doc.page_count > settings.max_pdf_pages:
            raise ValueError(
                f"PDF has {doc.page_count} pages; the limit is {settings.max_pdf_pages}."
            )
        if not doc.is_pdf or not doc.page_count:
            raise ValueError("Upload a PDF with at least one page.")
        local_texts = [page.get_text("text").strip() for page in doc]
        if settings.is_mock_ai:
            texts = local_texts
        else:
            from app.services.sarvam.client import SarvamUnavailable, get_sarvam_client

            texts = list(local_texts)
            deficient = [i for i, t in enumerate(local_texts) if len(t) < _MIN_LOCAL_TEXT_CHARS]
            if deficient:
                logger.info(
                    "extract_pdf: %d/%d pages need Vision OCR", len(deficient), doc.page_count
                )
                batches = [
                    deficient[i : i + _VISION_BATCH_PAGES]
                    for i in range(0, len(deficient), _VISION_BATCH_PAGES)
                ]

                # Build batch PDFs here (a shared PyMuPDF doc is not thread-safe);
                # only the Vision network calls run in parallel below.
                payloads = []
                for indices in batches:
                    with fitz.open() as batch:
                        for page_no in indices:
                            batch.insert_pdf(doc, from_page=page_no, to_page=page_no)
                        data = batch.tobytes(garbage=3, deflate=True)
                    if len(data) > 100 * 1024 * 1024:
                        raise ValueError(
                            "PDF batch exceeds Vision's 100 MiB limit. Split the PDF."
                        )
                    payloads.append((indices, data))

                client = get_sarvam_client()
                done = doc.page_count - len(deficient)
                with ThreadPoolExecutor(max_workers=_VISION_WORKERS) as pool:
                    futures = {
                        pool.submit(client.parse_document, data, language, len(indices)): indices
                        for indices, data in payloads
                    }
                    for future in as_completed(futures):
                        indices = futures[future]
                        for page_no, text in zip(indices, future.result(), strict=True):
                            texts[page_no] = text
                        done += len(indices)
                        logger.info(
                            "Vision batch done: %d/%d pages extracted", done, doc.page_count
                        )
                        if on_progress:
                            on_progress(done)
            elif on_progress:
                on_progress(doc.page_count)
            if not any(texts):
                raise SarvamUnavailable("Vision found no readable text. Check the PDF and retry.")
        pages = list(enumerate(texts, 1))
        meta = doc.metadata or {}
        toc = [(lvl, title.strip(), page) for lvl, title, page in doc.get_toc() if page >= 1]
        return ExtractedDoc(
            title=meta.get("title", "") or "",
            author=meta.get("author", "") or "",
            page_count=len(pages),
            pages=pages,
            toc=toc,
        )


def chunk_text(text: str, chunk_tokens: int, overlap: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    step = max(1, chunk_tokens - overlap)
    chunks = []
    for start in range(0, len(words), step):
        piece = " ".join(words[start : start + chunk_tokens])
        if piece.strip():
            chunks.append(piece)
        if start + chunk_tokens >= len(words):
            break
    return chunks


def detect_chapters(doc: ExtractedDoc) -> list[tuple[str, int, int]]:
    """Return (title, start_page, end_page) per chapter."""
    total = max(1, doc.page_count)
    if doc.toc:
        points = sorted({min(max(p, 1), total): t for _lvl, t, p in doc.toc}.items())
        out = []
        for i, (page, title) in enumerate(points):
            end = points[i + 1][0] - 1 if i + 1 < len(points) else total
            out.append((title, page, end))
        return out or [("Complete text", 1, total)]

    hits: list[tuple[int, str]] = []
    for page_no, text in doc.pages:
        for match in _CHAPTER_RE.finditer(text):
            line = match.group(0).strip().splitlines()[0][:120]
            hits.append((page_no, line))
            break
    if hits:
        out = []
        for i, (page, title) in enumerate(hits):
            end = hits[i + 1][0] - 1 if i + 1 < len(hits) else total
            out.append((title, page, max(page, end)))
        return out

    # Fallback: page-range sections of ~20 pages. A book that fits in one
    # section gets its real title instead of a fake "Pages 1–6" chapter.
    if total <= 20:
        return [(doc.title.strip() if doc.title and doc.title.strip() else "Complete text", 1, total)]
    sections = []
    start = 1
    while start <= total:
        end = min(total, start + 19)
        sections.append((f"Pages {start}–{end}", start, end))
        start = end + 1
    return sections


def process_book(db: Session, book: Book, job: ProcessingJob | None = None) -> Book:
    """Full ingestion pipeline. Safe to run from a background worker."""
    settings = get_settings()
    if job is not None:
        # Background tasks and the worker can see the same billable job.
        claimed = db.scalar(
            update(ProcessingJob)
            .where(
                ProcessingJob.id == job.id,
                ProcessingJob.book_id == book.id,
                ProcessingJob.status == "queued",
            )
            .values(status="running", attempts=ProcessingJob.attempts + 1)
            .returning(ProcessingJob.id)
        )
        if not claimed:
            db.rollback()
            return book
    book.status = "processing"
    db.commit()
    try:

        def _progress(done_pages: int) -> None:
            # Fresh session: Vision batches report from worker threads, and
            # the UI polls page_count to show extraction is moving.
            from app.db.session import SessionLocal

            with SessionLocal() as progress_db:
                progress_db.execute(
                    update(Book).where(Book.id == book.id).values(page_count=done_pages)
                )
                progress_db.commit()

        doc = extract_pdf(_local_pdf_path(book), book.language, on_progress=_progress)
        pieces = [
            (page, piece)
            for page, text in doc.pages
            for piece in chunk_text(text, settings.chunk_tokens, settings.chunk_overlap_tokens)
        ]
        vectors = passage_vectors([piece for _, piece in pieces])
        book.title = book.title if book.title != "Untitled" else (doc.title or "Untitled")
        book.author = book.author or doc.author
        book.page_count = doc.page_count

        chapters = detect_chapters(doc)
        chapter_starts = [s for _t, s, _e in chapters]

        def chapter_for(page: int) -> int:
            # Chapters are sorted, non-overlapping ranges: bisect on starts
            # instead of linearly scanning per page/piece.
            return max(0, bisect_right(chapter_starts, page) - 1)

        chapter_rows = [
            BookChapter(book_id=book.id, title=t, ordinal=i, start_page=s, end_page=e)
            for i, (t, s, e) in enumerate(chapters)
        ]
        db.add_all(chapter_rows)
        db.flush()

        word_total = 0
        page_rows = []
        for page_no, text in doc.pages:
            needs_ocr = settings.is_mock_ai and len(text.strip()) < 40
            word_total += len(text.split())
            page_rows.append(
                BookPage(
                    book_id=book.id,
                    page_number=page_no,
                    chapter_id=chapter_rows[chapter_for(page_no)].id,
                    text=text,
                    needs_ocr=needs_ocr,
                )
            )
        db.add_all(page_rows)
        book.word_count = word_total

        book.status = "indexing"
        db.add_all(
            DocumentChunk(
                book_id=book.id,
                chapter_id=chapter_rows[chapter_for(page)].id,
                owner_id=book.owner_id,
                page_start=page,
                page_end=page,
                text=piece,
                embedding=vector,
                # chunk_text joins words with single spaces, so spaces+1 is exact.
                token_count=piece.count(" ") + 1 if piece else 0,
                ordinal=ordinal,
            )
            for ordinal, ((page, piece), vector) in enumerate(zip(pieces, vectors, strict=True))
        )
        book.status = "ready"
        book.error_message = ""
        if job is not None:
            job.status = "completed"
        db.commit()
        return book
    except Exception as exc:
        db.rollback()
        book.status = "failed"
        # Plain RuntimeError here is a library failure (e.g. PyMuPDF "Failed
        # to open file 'data\books\...pdf'") — never surface internal paths.
        # SarvamUnavailable is a RuntimeError subclass with safe messages.
        from app.services.sarvam.client import SarvamUnavailable

        book.error_message = (
            str(exc)[:500]
            if isinstance(exc, (ValueError, SarvamUnavailable))
            else "This PDF could not be read. It may be truncated or corrupt — please upload a fresh copy."
            if type(exc) is RuntimeError
            else "PDF processing failed. Check the file and retry."
        )
        if job is not None:
            job.status = "failed"
            job.error_message = book.error_message
        db.commit()
        return book


def _local_pdf_path(book: Book) -> Path:
    """Resolve a book's PDF to a local path, downloading object-storage copies."""
    from app.services import storage as object_storage

    parsed = object_storage.parse_s3_uri(book.storage_path or "")
    if parsed is None:
        return Path(book.storage_path)
    _bucket, key = parsed
    settings = get_settings()
    local = settings.storage_dir / f"{book.id}.pdf"
    if not local.is_file():
        object_storage.download(key, local, settings.max_upload_mb * 1024 * 1024)
    return local


def source_available(storage_path: str | None) -> bool:
    if not storage_path:
        return False
    from app.services import storage as object_storage

    if object_storage.parse_s3_uri(storage_path) is not None:
        return True
    return Path(storage_path).is_file()


def remove_pdf(path: str | None) -> None:
    if path:
        from app.services import storage as object_storage

        parsed = object_storage.parse_s3_uri(path)
        if parsed is not None:
            object_storage.delete(parsed[1])
            return
        file = Path(path)
        if file.parent.resolve() == get_settings().storage_dir.resolve() and file.is_file():
            file.unlink(missing_ok=True)
