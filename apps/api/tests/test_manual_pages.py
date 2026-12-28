import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.main import app
from app.models import BookPage, DocumentChunk
from app.routes import books
from tests.test_r1_flow import make_pdf_bytes, register


@pytest.mark.parametrize("index_fails", [False, True])
def test_manual_page_replacement_keeps_index_and_metadata_consistent(index_fails, monkeypatch):
    with TestClient(app) as client:
        headers = register(client, f"manual-page-{index_fails}@example.com")
        uploaded = client.post(
            "/api/v1/books/upload",
            headers=headers,
            files={"file": ("science.pdf", make_pdf_bytes(), "application/pdf")},
        )
        assert uploaded.status_code == 201
        book_id = uploaded.json()["id"]
        path = f"/api/v1/books/{book_id}"
        before = client.get(path, headers=headers).json()
        original = client.get(path + "/pages/1", headers=headers).json()
        with SessionLocal() as db:
            old_ids = list(
                db.scalars(select(DocumentChunk.id).where(DocumentChunk.book_id == book_id))
            )

        if index_fails:

            def fail(_pieces):
                raise HTTPException(502, "Index unavailable")

            monkeypatch.setattr(books, "_index", fail)
        text = "Glaciers store fresh water and move slowly down mountain valleys."
        response = client.post(path + "/chunks/manual", headers=headers, json={"text": text})
        assert response.status_code == (502 if index_fails else 201)
        page = client.get(path + "/pages/1", headers=headers).json()
        current = client.get(path, headers=headers).json()
        with SessionLocal() as db:
            chunks = list(db.scalars(select(DocumentChunk).where(DocumentChunk.book_id == book_id)))
            assert len(list(db.scalars(select(BookPage).where(BookPage.book_id == book_id)))) == 1
            if index_fails:
                assert page == original
                assert current["word_count"] == before["word_count"]
                assert [c.id for c in chunks] == old_ids
            else:
                assert page["text"] == text
                assert page["chapter_id"] == original["chapter_id"]
                assert len(chunks) == 1
                assert chunks[0].text == text
                assert chunks[0].id not in old_ids
                assert chunks[0].chapter_id == original["chapter_id"]
                assert current["word_count"] == len(text.split())


def test_notes_count_words_and_order_chunks_across_pages():
    with TestClient(app) as client:
        headers = register(client, "notes-count@example.com")
        created = client.post(
            "/api/v1/books", headers=headers, json={"title": "Notes", "text": "one two three"}
        )
        assert created.status_code == 201
        assert created.json()["word_count"] == 3
        book_id = created.json()["id"]
        for page, text in [(2, "four five"), (1, "six seven eight nine")]:
            response = client.post(
                f"/api/v1/books/{book_id}/chunks/manual",
                headers=headers,
                json={"page": page, "text": text},
            )
            assert response.status_code == 201
        assert response.json()["word_count"] == 6
        assert response.json()["page_count"] == 2
        with SessionLocal() as db:
            chunks = list(
                db.scalars(
                    select(DocumentChunk)
                    .where(DocumentChunk.book_id == book_id)
                    .order_by(DocumentChunk.ordinal)
                )
            )
            assert [c.page_start for c in chunks] == [1, 2]
            assert [c.ordinal for c in chunks] == [0, 1]
