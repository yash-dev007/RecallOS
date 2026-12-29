"""Library, reader, progress and annotation routes (spec §11)."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC
from pathlib import Path

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy import Select, case, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import get_current_user
from app.db.session import SessionLocal, get_db
from app.languages import PDF_LANGUAGE_PATTERN
from app.models import (
    Annotation,
    Book,
    BookPage,
    Concept,
    ConceptSource,
    Conversation,
    DocumentChunk,
    ProcessingJob,
    Profile,
    ReadingProgress,
    ReadingSession,
)
from app.schemas import (
    AnnotationCreate,
    BookCreate,
    ManualText,
    ReadingSessionCreate,
    ReadingSessionPatch,
    UploadCompleteRequest,
    UploadUrlRequest,
)
from app.services import storage as object_storage
from app.services.documents.pdf import (
    chunk_text,
    content_hash,
    process_book,
    remove_pdf,
    source_available,
)
from app.services.retrieval.embeddings import passage_vectors
from app.services.sarvam.client import EMBEDDING_SIZE, SarvamUnavailable
from app.services.serializers import book_out, chapter_out

router = APIRouter(tags=["library"])

# Serverless hosts (Vercel) reject multipart bodies above ~4.5 MB, so the web
# client sends larger PDFs straight to object storage via a presigned URL.
DIRECT_UPLOAD_THRESHOLD_MB = 4


@router.get("/upload-limits")
def upload_limits() -> dict:
    settings = get_settings()
    return {
        "max_upload_mb": settings.max_upload_mb,
        "max_pdf_pages": settings.max_pdf_pages,
        "direct_upload_threshold_mb": DIRECT_UPLOAD_THRESHOLD_MB,
        "direct_upload_enabled": object_storage.enabled(),
    }


def owned_book(db: Session, user: Profile, book_id: str) -> Book:
    book = db.get(Book, book_id)
    if book is None or book.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Book not found")
    return book


def _process(book_id: str, job_id: str) -> None:
    db = SessionLocal()
    try:
        book = db.get(Book, book_id)
        job = db.get(ProcessingJob, job_id)
        if book is not None and job is not None:
            process_book(db, book, job)
    finally:
        db.close()


def _enqueue(db: Session, book: Book, background: BackgroundTasks | None) -> ProcessingJob:
    job = ProcessingJob(book_id=book.id, kind="pdf_ingest", status="queued")
    db.add(job)
    db.commit()
    db.refresh(job)
    if background is not None:
        background.add_task(_process, book.id, job.id)
    return job


def _validate_pdf_upload(data: bytes | None = None, path: Path | None = None) -> None:
    """Reject encrypted/unreadable (e.g. truncated) PDFs at upload instead of
    accepting them and failing minutes later in background processing."""
    import pymupdf as fitz

    settings = get_settings()
    unreadable = (
        status.HTTP_400_BAD_REQUEST,
        "This PDF could not be read. It may be truncated or corrupt — please upload a fresh copy.",
    )
    # A truncated file has no %%EOF trailer; MuPDF would otherwise repair-open
    # some of them and fail only later during processing.
    if data is not None:
        tail = data[-2048:]
    else:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 2048))
            tail = fh.read()
    if b"%%EOF" not in tail:
        raise HTTPException(*unreadable)
    try:
        doc = (
            fitz.open(stream=data, filetype="pdf")
            if data is not None
            else fitz.open(path)
        )
    except Exception:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This PDF could not be read. It may be truncated or corrupt — please upload a fresh copy.",
        ) from None
    with doc:
        if doc.needs_pass:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "This PDF is encrypted. Please upload an unencrypted copy.",
            )
        if not doc.page_count:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "This PDF could not be read. It may be truncated or corrupt — please upload a fresh copy.",
            )
        if doc.page_count > settings.max_pdf_pages:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                f"PDF has {doc.page_count} pages; the limit is {settings.max_pdf_pages}.",
            )
        try:  # touch first/last page so a broken xref fails here, not later
            doc.load_page(0)
            if doc.page_count > 1:
                doc.load_page(doc.page_count - 1)
        except Exception:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "This PDF could not be read. It may be truncated or corrupt — please upload a fresh copy.",
            ) from None


@router.post("/books", status_code=status.HTTP_201_CREATED)
def create_book(
    body: BookCreate,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    title = body.title.strip() or "Untitled"
    manual_hash = "manual-" + hashlib.sha256(title.casefold().encode()).hexdigest()
    book = Book(
        owner_id=user.id,
        title=title,
        author=body.author,
        category=body.category,
        language=body.language,
        content_hash=manual_hash,
    )
    duplicate = db.scalar(
        select(Book.id).where(Book.owner_id == user.id, Book.content_hash == manual_hash)
    )
    if duplicate:
        raise HTTPException(
            409, "A notes book with this title already exists. Choose another title."
        )
    if body.text is not None:
        _add_page(db, book, body.text, 1)
    db.add(book)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409, "A notes book with this title already exists. Choose another title."
        ) from None
    db.refresh(book)
    return book_out(book)


@router.post("/books/upload", status_code=status.HTTP_201_CREATED)
def upload_book(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    language: str = Query("en-IN", pattern=PDF_LANGUAGE_PATTERN),
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    # Sync handler: FastAPI runs it in a threadpool, so hashing/writing up to
    # 100 MB (and the sync DB work) never blocks the event loop.
    settings = get_settings()
    data = file.file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"File exceeds the {settings.max_upload_mb} MB upload limit",
        )
    if not data.startswith(b"%PDF-"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only PDF files are accepted")
    _validate_pdf_upload(data=data)
    digest = content_hash(data)
    duplicate = db.scalar(select(Book).where(Book.owner_id == user.id, Book.content_hash == digest))
    if duplicate:
        raise HTTPException(status.HTTP_409_CONFLICT, "This PDF is already in your library")

    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    stored = settings.storage_dir / f"{uuid.uuid4()}.pdf"
    stored.write_bytes(data)

    book = Book(
        owner_id=user.id,
        title=Path(file.filename or "book.pdf").stem.replace("_", " "),
        language=language,
        content_hash=digest,
        storage_path=str(stored),
        status="uploaded",
    )
    db.add(book)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        stored.unlink(missing_ok=True)
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This PDF is already in your library"
        ) from None
    db.refresh(book)
    _enqueue(db, book, background)
    return book_out(book)


@router.post("/books/upload-url")
def upload_url(body: UploadUrlRequest, user: Profile = Depends(get_current_user)) -> dict:
    """Mint a presigned URL so the browser uploads straight to object storage.

    Hosting functions reject request bodies over ~4.5 MB (413), which most
    real PDFs exceed; multipart /books/upload remains for small local files.
    """
    if not object_storage.enabled():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Direct upload is not configured on this deployment",
        )
    if not body.filename.lower().endswith(".pdf"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only PDF files are accepted")
    key = f"books/{user.id}/{uuid.uuid4()}.pdf"
    return {"url": object_storage.presigned_url("PUT", key), "key": key, "expires_in": 3600}


@router.post("/books/upload-complete", status_code=status.HTTP_201_CREATED)
def complete_upload(
    body: UploadCompleteRequest,
    background: BackgroundTasks,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()
    if not object_storage.enabled():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Direct upload is not configured on this deployment",
        )
    if not body.key.startswith(f"books/{user.id}/") or not body.key.lower().endswith(".pdf"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid upload key")
    if not body.filename.lower().endswith(".pdf"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only PDF files are accepted")

    local = settings.storage_dir / f"{uuid.uuid4()}.pdf"
    try:
        _size, digest = object_storage.download(
            body.key, local, settings.max_upload_mb * 1024 * 1024
        )
    except object_storage.StorageTooLarge as exc:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"File exceeds the {settings.max_upload_mb} MB upload limit",
        ) from exc
    except object_storage.StorageObjectMissing as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Upload did not reach storage; try again"
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "Could not fetch the uploaded file from storage"
        ) from exc

    with open(local, "rb") as fh:
        magic = fh.read(5)
    if magic != b"%PDF-":
        local.unlink(missing_ok=True)
        object_storage.delete(body.key)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only PDF files are accepted")
    try:
        _validate_pdf_upload(path=local)
    except HTTPException:
        local.unlink(missing_ok=True)
        object_storage.delete(body.key)
        raise

    duplicate = db.scalar(select(Book).where(Book.owner_id == user.id, Book.content_hash == digest))
    if duplicate:
        local.unlink(missing_ok=True)
        object_storage.delete(body.key)
        raise HTTPException(status.HTTP_409_CONFLICT, "This PDF is already in your library")

    book = Book(
        owner_id=user.id,
        title=Path(body.filename).stem.replace("_", " "),
        language=body.language,
        content_hash=digest,
        storage_path=object_storage.s3_uri(settings.storage_bucket, body.key),
        status="uploaded",
    )
    db.add(book)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        local.unlink(missing_ok=True)
        object_storage.delete(body.key)
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This PDF is already in your library"
        ) from None
    db.refresh(book)
    local.replace(settings.storage_dir / f"{book.id}.pdf")
    _enqueue(db, book, background)
    return book_out(book)


@router.get("/books")
def list_books(
    q: str = Query(""),
    limit: int = Query(200, ge=1, le=1000),
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    stmt = select(Book).where(Book.owner_id == user.id)
    if q:
        if db.get_bind().dialect.name == "postgresql":
            escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            like = f"%{escaped}%"
            stmt = stmt.where(
                Book.title.ilike(like, escape="\\") | Book.author.ilike(like, escape="\\")
            )
        else:
            stmt = stmt.where(Book.title.contains(q, autoescape=True) | Book.author.contains(q, autoescape=True))
    stmt = stmt.order_by(Book.created_at.desc()).limit(limit)
    return [book_out(b) for b in db.scalars(stmt)]


@router.get("/books/{book_id}")
def get_book(
    book_id: str,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    book = owned_book(db, user, book_id)
    progress = db.scalar(
        select(ReadingProgress).where(
            ReadingProgress.user_id == user.id, ReadingProgress.book_id == book.id
        )
    )
    out = book_out(book)
    out["can_reindex"] = (
        not get_settings().is_mock_ai
        and book.status == "ready"
        and db.scalar(_local_chunks(book).with_only_columns(DocumentChunk.id).limit(1)) is not None
    )
    out["progress"] = (
        {"page": progress.page, "percent": progress.percent}
        if progress
        else {"page": 1, "percent": 0}
    )
    return out


@router.delete("/books/{book_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_book(
    book_id: str,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    book = owned_book(db, user, book_id)
    path = book.storage_path
    sources = select(ConceptSource.concept_id)
    db.execute(
        delete(Conversation).where(Conversation.user_id == user.id, Conversation.book_id == book.id)
    )
    db.execute(
        delete(Concept).where(
            Concept.user_id == user.id,
            Concept.id.in_(sources.where(ConceptSource.book_id == book.id)),
            Concept.id.not_in(sources.where(ConceptSource.book_id != book.id)),
        )
    )
    db.delete(book)
    db.commit()
    remove_pdf(path)


@router.get("/books/{book_id}/status")
def book_status(
    book_id: str,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    book = owned_book(db, user, book_id)
    job = db.scalar(
        select(ProcessingJob)
        .where(ProcessingJob.book_id == book.id)
        .order_by(ProcessingJob.created_at.desc())
    )
    return {
        "status": book.status,
        "error_message": book.error_message,
        "page_count": book.page_count,
        "job_status": job.status if job else None,
    }


@router.post("/books/{book_id}/retry", status_code=status.HTTP_202_ACCEPTED)
def retry_book(
    book_id: str,
    background: BackgroundTasks,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    book = owned_book(db, user, book_id)
    if not source_available(book.storage_path):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Source PDF is missing; re-upload the book"
        )
    claimed = db.scalar(
        update(Book)
        .where(
            Book.id == book.id,
            Book.owner_id == user.id,
            Book.status.in_(["failed", "ocr_required"]),
        )
        .values(status="uploaded", error_message="")
        .returning(Book.id)
    )
    if not claimed:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only failed PDF jobs can be retried")
    job = _enqueue(db, book, background)
    return {"job_id": job.id, "status": job.status}


@router.get("/books/{book_id}/chapters")
def list_chapters(
    book_id: str,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    book = owned_book(db, user, book_id)
    return [chapter_out(c) for c in book.chapters]


@router.get("/books/{book_id}/pages/{page}")
def get_page(
    book_id: str,
    page: int,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    book = owned_book(db, user, book_id)
    row = db.scalar(
        select(BookPage).where(BookPage.book_id == book.id, BookPage.page_number == page)
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Page not found")
    return {
        "book_id": book.id,
        "page": row.page_number,
        "text": row.text,
        "needs_ocr": row.needs_ocr,
        "chapter_id": row.chapter_id,
        "total_pages": book.page_count,
    }


def _local_chunks(book: Book) -> Select[tuple[DocumentChunk]]:
    return select(DocumentChunk).where(
        DocumentChunk.book_id == book.id,
        DocumentChunk.owner_id == book.owner_id,
        DocumentChunk.embedding[EMBEDDING_SIZE - 1].as_float().is_(None),
    )


def _index(pieces: list[str]) -> list[list[float]]:
    try:
        return passage_vectors(pieces)
    except SarvamUnavailable as exc:
        raise HTTPException(502, "Search indexing failed. Retry later.") from exc


def _run_reindex(book_id: str, chunk_ids: list[str]) -> None:
    """Embed local chunks in the background; failures leave the old index intact."""
    db = SessionLocal()
    try:
        chunks = list(
            db.scalars(select(DocumentChunk).where(DocumentChunk.id.in_(chunk_ids)))
        )
        if not chunks:
            return
        vectors = passage_vectors([chunk.text for chunk in chunks])
        for chunk, vector in zip(chunks, vectors, strict=True):
            chunk.embedding = vector
        db.commit()
    except SarvamUnavailable:
        db.rollback()  # existing search index is untouched
    finally:
        db.close()


@router.post("/books/{book_id}/reindex", status_code=status.HTTP_202_ACCEPTED)
def reindex_book(
    background: BackgroundTasks,
    book_id: str,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    book = owned_book(db, user, book_id)
    if get_settings().is_mock_ai or book.status != "ready":
        raise HTTPException(409, "Hosted search requires live mode and a ready book")
    chunk_ids = list(db.scalars(_local_chunks(book).with_only_columns(DocumentChunk.id)))
    if chunk_ids:
        background.add_task(_run_reindex, book.id, chunk_ids)
    return {"indexed": len(chunk_ids), "queued": bool(chunk_ids)}


@router.post("/books/{book_id}/chunks/manual", status_code=status.HTTP_201_CREATED)
def add_manual_text(
    book_id: str,
    body: ManualText,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    book = owned_book(db, user, book_id)
    _add_page(db, book, body.text, body.page)
    db.commit()
    return book_out(book)


def _add_page(db: Session, book: Book, text: str, page: int) -> None:
    settings = get_settings()
    pieces = chunk_text(text, settings.chunk_tokens, settings.chunk_overlap_tokens)
    if not pieces:
        raise HTTPException(422, "Enter some text first")
    vectors = _index(pieces)
    if book.id is None:
        db.add(book)
        db.flush()
    existing = db.scalar(
        select(BookPage).where(BookPage.book_id == book.id, BookPage.page_number == page)
    )
    old_words = len(existing.text.split()) if existing else 0
    if existing is None:
        db.add(BookPage(book_id=book.id, page_number=page, text=text))
    else:
        existing.text = text
        existing.needs_ocr = False
    # Index the replacement first, so a provider failure leaves the old page intact.
    # Ordinals stay dense with two bulk statements instead of renumbering the
    # whole book (chunks of earlier pages keep theirs; later pages shift by delta).
    old_chunk_count = (
        db.scalar(
            select(func.count()).where(
                DocumentChunk.book_id == book.id,
                DocumentChunk.page_start == page,
                DocumentChunk.page_end == page,
            )
        )
        or 0
    )
    base_ordinal = (
        db.scalar(
            select(func.count()).where(
                DocumentChunk.book_id == book.id, DocumentChunk.page_start < page
            )
        )
        or 0
    )
    db.execute(
        delete(DocumentChunk).where(
            DocumentChunk.book_id == book.id,
            DocumentChunk.page_start == page,
            DocumentChunk.page_end == page,
        )
    )
    delta = len(pieces) - old_chunk_count
    if delta:
        db.execute(
            update(DocumentChunk)
            .where(DocumentChunk.book_id == book.id, DocumentChunk.page_start > page)
            .values(ordinal=DocumentChunk.ordinal + delta)
        )
    for i, (piece, vector) in enumerate(zip(pieces, vectors, strict=True)):
        db.add(
            DocumentChunk(
                book_id=book.id,
                chapter_id=existing.chapter_id if existing else None,
                owner_id=book.owner_id,
                page_start=page,
                page_end=page,
                text=piece,
                embedding=vector,
                token_count=len(piece.split()),
                ordinal=base_ordinal + i,
            )
        )
    db.flush()
    book.word_count = (book.word_count or 0) - old_words + len(text.split())
    book.page_count = max(book.page_count, page)
    book.status = "ready"
    book.error_message = ""


# --------------------------------------------------------------- reading state


@router.post("/reading/sessions", status_code=status.HTTP_201_CREATED)
def start_reading_session(
    body: ReadingSessionCreate,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    owned_book(db, user, body.book_id)
    session = ReadingSession(user_id=user.id, book_id=body.book_id)
    db.add(session)
    db.commit()
    db.refresh(session)
    return {"id": session.id, "book_id": session.book_id}


@router.patch("/reading/sessions/{session_id}")
def patch_reading_session(
    session_id: str,
    body: ReadingSessionPatch,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    # Take the session write lock before checking the turn count, including on SQLite.
    minutes = body.minutes or 0.0
    session = db.scalar(
        update(ReadingSession)
        .where(ReadingSession.id == session_id, ReadingSession.user_id == user.id)
        .values(
            minutes=case((ReadingSession.minutes < minutes, minutes), else_=ReadingSession.minutes)
        )
        .returning(ReadingSession)
        .execution_options(populate_existing=True)
    )
    if session is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reading session not found")
    stale = body.pages_read is not None and body.pages_read < session.pages_read
    if body.pages_read is not None and not stale:
        session.pages_read = body.pages_read
    if body.ended:
        from datetime import datetime

        session.ended_at = datetime.now(UTC)
    if body.page is not None and not stale:
        book = db.get(Book, session.book_id)
        if not book or body.page > book.page_count:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Page outside this book")
        progress = db.scalar(
            select(ReadingProgress).where(
                ReadingProgress.user_id == user.id, ReadingProgress.book_id == session.book_id
            )
        )
        percent = (body.page / book.page_count * 100) if book and book.page_count else 0.0
        if progress is None:
            progress = ReadingProgress(
                user_id=user.id, book_id=session.book_id, page=body.page, percent=percent
            )
            db.add(progress)
        else:
            progress.page = body.page
            progress.percent = percent
    db.commit()
    return {"id": session.id, "pages_read": session.pages_read, "minutes": session.minutes}


# --------------------------------------------------------------- annotations


@router.post("/annotations", status_code=status.HTTP_201_CREATED)
def create_annotation(
    body: AnnotationCreate,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    book = owned_book(db, user, body.book_id)
    if body.kind not in {"bookmark", "highlight", "note"}:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "kind must be bookmark, highlight or note")
    if book.page_count and body.page > book.page_count:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Page outside this book")
    ann = Annotation(
        user_id=user.id,
        book_id=body.book_id,
        kind=body.kind,
        page=body.page,
        quoted_text=body.quoted_text,
        body=body.body,
        color=body.color,
    )
    db.add(ann)
    db.commit()
    db.refresh(ann)
    return {
        "id": ann.id,
        "kind": ann.kind,
        "page": ann.page,
        "quoted_text": ann.quoted_text,
        "body": ann.body,
    }


@router.get("/books/{book_id}/annotations")
def list_annotations(
    book_id: str,
    limit: int = Query(200, ge=1, le=1000),
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    owned_book(db, user, book_id)
    rows = db.scalars(
        select(Annotation)
        .where(Annotation.user_id == user.id, Annotation.book_id == book_id)
        .order_by(Annotation.created_at.desc())
        .limit(limit)
    )
    return [
        {
            "id": a.id,
            "kind": a.kind,
            "page": a.page,
            "quoted_text": a.quoted_text,
            "body": a.body,
            "color": a.color,
        }
        for a in rows
    ]


@router.delete("/annotations/{annotation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_annotation(
    annotation_id: str,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    ann = db.get(Annotation, annotation_id)
    if ann is None or ann.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Annotation not found")
    db.delete(ann)
    db.commit()


__all__ = ["owned_book", "router"]
