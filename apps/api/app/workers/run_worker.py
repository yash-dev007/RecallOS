"""PostgreSQL-backed job queue worker (also usable when the API runs inline).

Run separately in production:  python -m app.workers.run_worker
Polls processing_jobs for queued pdf_ingest jobs and runs the shared pipeline.
"""

from __future__ import annotations

import time

from sqlalchemy import select

from app.db.session import SessionLocal, init_db
from app.models import ProcessingJob
from app.services.documents.pdf import process_book


def run() -> None:
    init_db()
    print("RecallOS worker started (polling processing_jobs)")
    while True:
        db = SessionLocal()
        try:
            job = db.scalar(
                select(ProcessingJob)
                .where(ProcessingJob.status == "queued")
                .order_by(ProcessingJob.created_at)
            )
            if job is None:
                time.sleep(2)
                continue
            from app.models import Book

            book = db.get(Book, job.book_id)
            if book is not None:
                process_book(db, book, job)
            else:
                job.status = "failed"
                job.error_message = "Book missing"
                db.commit()
        except Exception as exc:  # keep the worker alive; job records the failure
            print(f"worker error: {type(exc).__name__}")
            db.rollback()
            time.sleep(2)
        finally:
            db.close()


if __name__ == "__main__":
    run()
