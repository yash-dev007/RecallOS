import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.main import app
from app.models import Concept, RevisionHistory, RevisionSchedule
from app.routes import learning
from tests.test_r1_flow import register


@pytest.mark.parametrize("existing", [False, True])
def test_parallel_reviews_preserve_schedule_versions(existing, monkeypatch):
    with TestClient(app) as client:
        headers = register(client, f"parallel-review-{existing}@example.com")
        user_id = client.get("/api/v1/me", headers=headers).json()["id"]
        with SessionLocal() as db:
            concept = Concept(user_id=user_id, name="Recall", normalized_name="recall")
            db.add(concept)
            db.flush()
            concept_id = concept.id
            if existing:
                learning.apply_review(db, user_id, concept, 80, "manual")
            db.commit()

        original_review = learning.review

        def slow_review(*args, **kwargs):
            # Keep the calculation open long enough for overlapping requests.
            time.sleep(0.1)
            return original_review(*args, **kwargs)

        monkeypatch.setattr(learning, "review", slow_review)
        start = Barrier(2)

        def submit(_index):
            start.wait(timeout=5)
            return client.post(
                "/api/v1/memory/review",
                headers=headers,
                json={
                    "concept_id": concept_id,
                    "score": 80,
                    "expected_version": 1 if existing else None,
                },
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(submit, range(2)))
        assert sorted(r.status_code for r in responses) == ([200, 409] if existing else [200, 200])
        with SessionLocal() as db:
            schedule = db.scalar(
                select(RevisionSchedule).where(RevisionSchedule.concept_id == concept_id)
            )
            assert schedule.version == 2
            assert schedule.repetitions == 2
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(RevisionHistory)
                    .where(RevisionHistory.concept_id == concept_id)
                )
                == 2
            )
