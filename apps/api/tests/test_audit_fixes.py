"""Regression checks for project-wide audit fixes."""

from fastapi.testclient import TestClient

from app.main import app
from tests.test_r1_flow import make_pdf_bytes, register


def test_manual_book_duplicates_and_title_collisions():
    with TestClient(app) as client:
        headers = register(client, "manual-dupes@example.org")
        first = client.post(
            "/api/v1/books", headers=headers, json={"title": "a b", "text": "hello world"}
        )
        assert first.status_code == 201
        again = client.post(
            "/api/v1/books", headers=headers, json={"title": "A B", "text": "other"}
        )
        assert again.status_code == 409
        distinct = client.post(
            "/api/v1/books", headers=headers, json={"title": "a-b", "text": "other"}
        )
        assert distinct.status_code == 201
        empty = client.post("/api/v1/books", headers=headers, json={"title": "empty"})
        assert empty.status_code == 201
        empty_again = client.post("/api/v1/books", headers=headers, json={"title": "empty"})
        assert empty_again.status_code == 409


def test_learning_session_validates_chapter_and_question_count():
    with TestClient(app) as client:
        headers = register(client, "session-bounds@example.org")
        book = client.post(
            "/api/v1/books/upload",
            headers=headers,
            files={"file": ("bounds.pdf", make_pdf_bytes(), "application/pdf")},
        ).json()
        bad_chapter = client.post(
            "/api/v1/learning/sessions",
            headers=headers,
            json={"book_id": book["id"], "chapter_id": "missing"},
        )
        assert bad_chapter.status_code == 404
        too_many = client.post(
            "/api/v1/learning/sessions",
            headers=headers,
            json={"book_id": book["id"], "question_count": 21},
        )
        assert too_many.status_code == 422


def test_tutor_ask_requires_a_question_and_bounds_are_enforced():
    with TestClient(app) as client:
        headers = register(client, "ask-bounds@example.org")
        book = client.post(
            "/api/v1/books/upload",
            headers=headers,
            files={"file": ("ask.pdf", make_pdf_bytes(), "application/pdf")},
        ).json()
        assert (
            client.post(
                "/api/v1/tutor/ask",
                headers=headers,
                json={"book_id": book["id"], "question": "   "},
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/v1/voice/speak",
                headers=headers,
                json={"text": "   ", "language": "en-IN"},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/tutor/explain",
                headers=headers,
                json={"book_id": book["id"], "text": "x" * 20_001},
            ).status_code
            == 422
        )


def test_upload_limits_endpoint_matches_configuration():
    from app.core.config import get_settings

    settings = get_settings()
    with TestClient(app) as client:
        response = client.get("/api/v1/upload-limits")
        assert response.status_code == 200
        data = response.json()
        assert data["max_upload_mb"] == settings.max_upload_mb
        assert data["max_pdf_pages"] == settings.max_pdf_pages
        assert data["direct_upload_threshold_mb"] == 4
        assert isinstance(data["direct_upload_enabled"], bool)


def test_annotation_page_must_exist_in_book():
    with TestClient(app) as client:
        headers = register(client, "annotation-page@example.org")
        book = client.post(
            "/api/v1/books/upload",
            headers=headers,
            files={"file": ("annot.pdf", make_pdf_bytes(), "application/pdf")},
        ).json()
        bad = client.post(
            "/api/v1/annotations",
            headers=headers,
            json={"book_id": book["id"], "kind": "bookmark", "page": 5},
        )
        assert bad.status_code == 422
        ok = client.post(
            "/api/v1/annotations",
            headers=headers,
            json={"book_id": book["id"], "kind": "bookmark", "page": 1},
        )
        assert ok.status_code == 201
