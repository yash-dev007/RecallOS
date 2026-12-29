"""PostgreSQL-backed job queue worker (also usable when the API runs inline).

Run separately in production:  python -m app.workers.run_worker
Polls processing_jobs for queued pdf_ingest jobs and runs the shared pipeline.
Four worker threads claim jobs concurrently (SKIP LOCKED on Postgres;
process_book's conditional queued->running update remains the final guard
against double-claims), so one long PDF no longer blocks the queue.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal, init_db
from app.models import Book, ProcessingJob
from app.services.documents.pdf import process_book

_WORKERS = 4
_POLL_SECONDS = 2


def _claim_next(db: Session) -> ProcessingJob | None:
    stmt = (
        select(ProcessingJob)
        .where(ProcessingJob.status == "queued")
        .order_by(ProcessingJob.created_at)
        .limit(1)
    )
    if db.get_bind().dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)
    return db.scalar(stmt)


def _worker_loop() -> None:
    while True:
        db = SessionLocal()
        try:
            job = _claim_next(db)
            if job is None:
                time.sleep(_POLL_SECONDS)
                continue
            book = db.get(Book, job.book_id)
            if book is not None:
                process_book(db, book, job)
            else:
                job.status = "failed"
                job.error_message = "Book missing"
                db.commit()
        except Exception as exc:  # keep the worker alive; job records the failure
            print(f"worker error: {type(exc).__name__}", flush=True)
            db.rollback()
            time.sleep(_POLL_SECONDS)
        finally:
            db.close()


def run() -> None:
    init_db()
    print(f"RecallOS worker started ({_WORKERS} threads, polling processing_jobs)", flush=True)
    with ThreadPoolExecutor(max_workers=_WORKERS) as pool:
        futures = [pool.submit(_worker_loop) for _ in range(_WORKERS)]
        for future in futures:
            future.result()


if __name__ == "__main__":
    run()
