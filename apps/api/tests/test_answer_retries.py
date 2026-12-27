from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.main import app
from app.models import LearningAnswer, RevisionHistory
from tests.test_r1_flow import register


@pytest.mark.parametrize("concurrent", [False, True])
def test_answer_retries_schedule_only_once(concurrent):
    with TestClient(app) as client:
        headers = register(client, f"answer-retries-{concurrent}@example.com")
        book = client.post(
            "/api/v1/books",
            headers=headers,
            json={
                "title": "Water cycle",
                "text": "The sun warms water in lakes and causes evaporation into the air.",
            },
        ).json()
        session = client.post(
            "/api/v1/learning/sessions",
            headers=headers,
            json={"book_id": book["id"], "question_count": 1},
        ).json()
        question = session["questions"][0]
        path = f"/api/v1/learning/sessions/{session['id']}/answers"

        def submit(key):
            response = client.post(
                path,
                headers=headers,
                json={
                    "question_id": question["id"],
                    "answer_text": "evaporation",
                    "idempotency_key": key,
                },
            )
            assert response.status_code == 201, response.text
            return response.json()

        if concurrent:
            with ThreadPoolExecutor(max_workers=3) as pool:
                results = list(pool.map(submit, ["", "retry-a", "retry-b"]))
        else:
            results = [submit(key) for key in ["", "retry-a", "retry-b"]]

        assert len({result["answer_id"] for result in results}) == 1
        assert sum(bool(result.get("duplicate")) for result in results) == 2
        assert sum(len(result["scheduled_revisions"]) for result in results) == 1
        with SessionLocal() as db:
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(LearningAnswer)
                    .where(LearningAnswer.session_id == session["id"])
                )
                == 1
            )
            user_id = client.get("/api/v1/me", headers=headers).json()["id"]
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(RevisionHistory)
                    .where(RevisionHistory.user_id == user_id)
                )
                == 1
            )
