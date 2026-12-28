"""Validate PDFs locally, then use Vision in live mode or local text for mock demos."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Book, BookChapter, BookPage, DocumentChunk, ProcessingJob
from app.services.retrieval.embeddings import passage_vectors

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


def extract_pdf(path: Path, language: str = "en-IN") -> ExtractedDoc:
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
        if settings.is_mock_ai:
            texts = [page.get_text("text").strip() for page in doc]
        else:
            from app.services.sarvam.client import SarvamUnavailable, get_sarvam_client

            texts = []
            for start in range(0, doc.page_count, 20):
                with fitz.open() as batch:
                    batch.insert_pdf(
                        doc, from_page=start, to_page=min(start + 19, doc.page_count - 1)
                    )
                    data = batch.tobytes(garbage=3, deflate=True)
                    if len(data) > 100 * 1024 * 1024:
                        raise ValueError("PDF batch exceeds Vision's 100 MiB limit. Split the PDF.")
                    texts.extend(
                        get_sarvam_client().parse_document(data, language, batch.page_count)
                    )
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

    # Fallback: page-range sections of ~20 pages.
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
        doc = extract_pdf(_local_pdf_path(book), book.language)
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

        def chapter_for(page: int) -> int:
            idx = 0
            for i, (_t, s, e) in enumerate(chapters):
                if s <= page <= e:
                    idx = i
            return idx

        chapter_rows = [
            BookChapter(book_id=book.id, title=t, ordinal=i, start_page=s, end_page=e)
            for i, (t, s, e) in enumerate(chapters)
        ]
        db.add_all(chapter_rows)
        db.flush()

        word_total = 0
        for page_no, text in doc.pages:
            needs_ocr = settings.is_mock_ai and len(text.strip()) < 40
            word_total += len(text.split())
            db.add(
                BookPage(
                    book_id=book.id,
                    page_number=page_no,
                    chapter_id=chapter_rows[chapter_for(page_no)].id,
                    text=text,
                    needs_ocr=needs_ocr,
                )
            )
        book.word_count = word_total

        book.status = "indexing"
        for ordinal, ((page, piece), vector) in enumerate(zip(pieces, vectors, strict=True)):
            db.add(
                DocumentChunk(
                    book_id=book.id,
                    chapter_id=chapter_rows[chapter_for(page)].id,
                    owner_id=book.owner_id,
                    page_start=page,
                    page_end=page,
                    text=piece,
                    embedding=vector,
                    token_count=len(piece.split()),
                    ordinal=ordinal,
                )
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
        book.error_message = (
            str(exc)[:500]
            if isinstance(exc, (ValueError, RuntimeError))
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
