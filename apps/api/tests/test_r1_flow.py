"""Deterministic R1 acceptance flow (spec §14) in mock AI mode."""

import io

import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient

from app.main import app


def make_pdf_bytes() -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    text = (
        "Chapter 1 Foundations of Memory\n"
        "Memory is the process by which the brain encodes, stores and retrieves "
        "information. Retrieval practice strengthens memory far more than rereading. "
        "When you recall an answer from memory, the neural pathways for that concept "
        "become stronger. Spaced repetition schedules reviews at increasing intervals, "
        "so concepts are revisited just before they would be forgotten. "
        "Photosynthesis is how plants convert sunlight, water and carbon dioxide "
        "into energy and growth. The plant uses sunlight energy to produce glucose."
    )
    page.insert_textbox(fitz.Rect(50, 50, 550, 800), text, fontsize=11)
    return doc.tobytes()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def register(client: TestClient, email: str) -> dict:
    r = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "password123", "display_name": "Test"},
    )
    assert r.status_code == 201, r.text
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_dashboard_counts_history_beyond_recent_windows(client: TestClient):
    from datetime import UTC, datetime, timedelta

    from app.db.session import SessionLocal
    from app.models import Book, LearningAnswer, LearningQuestion, LearningSession, ReadingSession

    headers = register(client, "history@example.com")
    uid = client.get("/api/v1/me", headers=headers).json()["id"]
    with SessionLocal() as db:
        book = Book(owner_id=uid, content_hash="history")
        db.add(book)
        db.flush()
        session = LearningSession(user_id=uid, book_id=book.id)
        db.add(session)
        db.flush()
        question = LearningQuestion(session_id=session.id, book_id=book.id, prompt="Explain")
        db.add(question)
        db.flush()
        now = datetime.now(UTC)
        for i in range(101):
            date = now - timedelta(days=i)
            db.add(
                ReadingSession(
                    user_id=uid,
                    book_id=book.id,
                    pages_read=2,
                    minutes=3,
                    started_at=date,
                    created_at=date,
                )
            )
            db.add(
                LearningAnswer(
                    session_id=session.id,
                    question_id=question.id,
                    score=80 if i < 50 else 0,
                    created_at=date,
                )
            )
        db.commit()

    overview = client.get("/api/v1/dashboard/overview", headers=headers).json()
    assert overview["answers_count"] == 101
    assert overview["recent_avg_score"] == 80
    stats = client.get("/api/v1/dashboard/reading-statistics", headers=headers).json()
    assert (stats["sessions"], stats["total_pages"], stats["total_minutes"]) == (101, 202, 303)
    assert len(stats["by_day"]) == 101


def test_history_includes_older_unfinished_tests_for_selected_book(client: TestClient):
    from app.db.session import SessionLocal
    from app.models import Book, LearningQuestion, LearningSession

    headers = register(client, "book-history@example.com")
    uid = client.get("/api/v1/me", headers=headers).json()["id"]
    with SessionLocal() as db:
        ids = []
        for title, count in [("First", 1), ("Second", 21)]:
            book = Book(owner_id=uid, title=title, content_hash=title)
            db.add(book)
            db.flush()
            ids.append(book.id)
            for _ in range(count):
                session = LearningSession(user_id=uid, book_id=book.id)
                db.add(session)
                db.flush()
                db.add(LearningQuestion(session_id=session.id, book_id=book.id, prompt="Explain"))
        db.commit()

    path = "/api/v1/learning/sessions"
    for book_id, count in zip(ids, [1, 21]):
        rows = client.get(path, params={"book_id": book_id}, headers=headers).json()
        assert len(rows) == count
        assert all(r["book_id"] == book_id and r["answered"] < r["total"] for r in rows)


def test_full_r1_workflow(client: TestClient):
    headers = register(client, "learner@example.com")

    pdf_bytes = make_pdf_bytes()
    upload = client.post(
        "/api/v1/books/upload",
        files={"file": ("memory.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        headers=headers,
    )
    assert upload.status_code == 201, upload.text
    book = upload.json()
    assert book["status"] in {"uploaded", "processing", "indexing", "ready"}

    status_r = client.get(f"/api/v1/books/{book['id']}/status", headers=headers)
    assert status_r.json()["status"] == "ready", status_r.text
    assert status_r.json()["page_count"] == 1

    chapters = client.get(f"/api/v1/books/{book['id']}/chapters", headers=headers).json()
    assert chapters and "Memory" in chapters[0]["title"]

    page = client.get(f"/api/v1/books/{book['id']}/pages/1", headers=headers).json()
    assert "Retrieval practice" in page["text"]

    # Duplicate upload is rejected per user.
    dup = client.post(
        "/api/v1/books/upload",
        files={"file": ("memory.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        headers=headers,
    )
    assert dup.status_code == 409

    # Marathi explanation of selected paragraph (mock provider).
    passage = "Retrieval practice strengthens memory far more than rereading."
    tutor = client.post(
        "/api/v1/tutor/explain",
        json={"text": passage, "language": "mr-IN", "book_id": book["id"], "page": 1},
        headers=headers,
    )
    assert tutor.status_code == 200, tutor.text
    assert tutor.json()["ai_mode"] == "mock"
    assert tutor.json()["text"]
    assert tutor.json()["source_references"] == [{"page": 1}]

    # Public landing sample also falls back to browser TTS in mock mode.
    sample = client.post("/api/v1/voice/sample", json={"language": "hi-IN"})
    assert sample.status_code == 200
    assert sample.json()["mode"] == "browser_tts_fallback"
    assert sample.json()["language"] == "hi-IN"

    # Speak falls back to browser TTS in mock mode.
    speak = client.post(
        "/api/v1/voice/speak",
        json={"text": tutor.json()["text"], "language": "mr-IN"},
        headers=headers,
    )
    assert speak.status_code == 200
    assert speak.json()["mode"] == "browser_tts_fallback"

    # Brain Test session + voice-style answer submission.
    session_r = client.post(
        "/api/v1/learning/sessions",
        json={"book_id": book["id"], "question_count": 3},
        headers=headers,
    )
    assert session_r.status_code == 201, session_r.text
    session = session_r.json()
    assert 0 < len(session["questions"]) <= 3
    question = session["questions"][0]
    graph = client.get("/api/v1/knowledge-graph", headers=headers).json()
    first = next(n for n in graph["nodes"] if n["name"] == question["prompt"])
    assert first["page"] == 1 and first["book_id"] == book["id"]
    assert "____" in first["name"] and "____" not in first["summary"]
    assert len(first["summary"].split()) >= 8 and first["sources"]

    answer = client.post(
        f"/api/v1/learning/sessions/{session['id']}/answers",
        json={
            "question_id": question["id"],
            "answer_text": "",
            "transcript": "Memory encodes stores and retrieves information, retrieval practice makes concepts stronger.",
            "idempotency_key": "test-key-1",
        },
        headers=headers,
    )
    assert answer.status_code == 201, answer.text
    evaluation = answer.json()["evaluation"]
    assert 0 <= evaluation["score"] <= 100

    # Idempotency: same key returns the same answer.
    again = client.post(
        f"/api/v1/learning/sessions/{session['id']}/answers",
        json={
            "question_id": question["id"],
            "answer_text": "something else",
            "idempotency_key": "test-key-1",
        },
        headers=headers,
    )
    assert again.json().get("duplicate") is True

    # Dashboard reflects persisted records; due concepts exist only if confident.
    overview = client.get("/api/v1/dashboard/overview", headers=headers).json()
    assert overview["answers_count"] >= 1
    concepts = client.get("/api/v1/memory/concepts", headers=headers).json()
    assert concepts
    due = client.get("/api/v1/memory/due", headers=headers).json()
    assert "due" in due and "daily_challenge" in due

    assert client.delete(f"/api/v1/books/{book['id']}", headers=headers).status_code == 204
    assert client.get("/api/v1/dashboard/overview", headers=headers).json()["answers_count"] == 0
    assert not client.get("/api/v1/memory/concepts", headers=headers).json()


def test_passage_recall_ignores_adverts_and_keeps_the_source_page():
    from app.services.learning.engine import mock_questions

    line = "The White Rabbit took a watch from its pocket and hurried away."
    questions = mock_questions(
        "[page 1] Download more free ebooks and subscribe to our newsletter. [page 4] " + line
    )
    assert len(questions) == 1
    question = questions[0]
    assert question["source_references"] == [4]
    assert question["prompt"].replace("____", question["expected_concepts"][0]) == line


def test_legacy_recall_only_blanks_the_scheduled_term():
    from app.services.learning.study import legacy_recall

    line = "Alice carried the rabbit through the garden before sunset."
    lines = [line, "The flowers in the meadow grew brighter every morning."]
    for term in ("Alice", "rabbit"):
        assert legacy_recall(term.lower(), lines) == (line.replace(term, "____"), line)
    assert legacy_recall("flower", lines) is None


@pytest.mark.parametrize("answer", ["किताब", "AI"])
def test_exact_recall_assessment(answer):
    import json

    from app.services.learning.engine import mock_evaluation

    result = mock_evaluation(
        json.dumps({"question": "____", "expected_concepts": [answer], "answer": answer})
    )
    assert result["score"] == 100 and result["confidence"] == "high"
    assert result["understood_concepts"] == [answer] and not result["missing_concepts"]
    assert result["concept_assessments"][0]["understood"]


def test_shared_generic_words_do_not_propose_a_connection():
    from app.routes.learning import link_evidence

    def card(text):
        return {"book_id": "book", "page": 1, "evidence": text}

    assert not link_evidence(card("She walked towards"), card("He walked towards"))
    assert link_evidence(card("Marley and Scrooge"), card("Scrooge and Marley"))
    assert link_evidence(card("a golden key"), card("the golden key"))["phrase"] == "golden key"
    assert not link_evidence(card("a golden key"), card("a golden key"))


def test_candidate_pairs_rank_distinct_passages_by_shared_terms():
    from app.routes.learning import _candidate_pairs

    cards = {
        "a": {"evidence": "golden key"},
        "b": {"evidence": "golden key opens doors"},
        "c": {"evidence": "golden key opens locks"},
        "duplicate": {"evidence": "golden key"},
        "single": {"evidence": "golden sunlight"},
        "library": {"evidence": "golden key opens gates", "library": True},
    }
    assert _candidate_pairs(cards) == [("b", "c"), ("a", "b"), ("a", "c")]


def test_questions_need_contiguous_evidence_from_a_real_page():
    from app.models import DocumentChunk
    from app.services.learning.engine import GeneratedQuestion
    from app.services.learning.study import grounded_questions

    text = "In her dream she asked 'Do cats eat bats?' and then reversed it."
    chunk = DocumentChunk(page_start=7, text=text)
    question = GeneratedQuestion(
        prompt="What did she ask?",
        expected_concepts=["cats eat bats"],
        source_references=[6],
        evidence="In her dream she asked ‘Do cats eat bats?’",
    )
    invented = question.model_copy(
        update={
            "prompt": "What happened on Mars?",
            "evidence": "She took a rocket to Mars.",
        }
    )
    missing = question.model_copy(update={"prompt": "No quote", "evidence": ""})
    matched = grounded_questions([invented, missing, question, question], [chunk])
    assert len(matched) == 1
    saved, source = matched[0]
    assert source.page_start == 7
    assert saved.evidence in text and "cats eat bats" in saved.evidence


def test_paraphrased_evidence_aligns_to_a_real_source_sentence():
    from app.models import DocumentChunk
    from app.services.learning.engine import GeneratedQuestion
    from app.services.learning.study import grounded_questions

    text = (
        "सूरज की गर्मी से झीलों, नदियों और समुद्रों का पानी वाष्प बनकर ऊपर उठता है। "
        "जब वाष्प ठंडी होती है तो वह छोटी बूंदों में बदलकर बादल बनाती है।"
    )
    chunk = DocumentChunk(page_start=1, text=text)
    question = GeneratedQuestion(
        prompt="सूरज की गर्मी से पानी वाष्प बनकर ऊपर क्यों उठता है?",
        expected_concepts=["वाष्प"],
        source_references=[1],
        evidence="सूरज की गर्मी से भापें, और जलकणों का पानी वाष्प बनकर ऊपर उठते हैं।",
    )
    invented = question.model_copy(
        update={
            "prompt": "Which planet is closest to the Sun?",
            "evidence": "Mercury is the smallest planet and the closest to the Sun in the whole solar system.",
        }
    )
    matched = grounded_questions([question, invented], [chunk])
    assert len(matched) == 1
    saved, source = matched[0]
    assert source.page_start == 1
    assert saved.evidence == (
        "सूरज की गर्मी से झीलों, नदियों और समुद्रों का पानी वाष्प बनकर ऊपर उठता है।"
    )


def test_evidence_index_cites_the_exact_candidate_sentence():
    from app.models import DocumentChunk
    from app.services.learning.engine import GeneratedQuestion
    from app.services.learning.study import evidence_candidates, grounded_questions

    text = (
        "सूरज की गर्मी से झीलों, नदियों और समुद्रों का पानी वाष्प बनकर ऊपर उठता है। "
        "जब वाष्प ठंडी होती है तो वह छोटी बूंदों में बदलकर बादल बनाती है।"
    )
    chunk = DocumentChunk(page_start=3, text=text)
    candidates = evidence_candidates([chunk])
    assert len(candidates) == 2
    question = GeneratedQuestion(
        prompt="बादल कैसे बनते हैं?",
        expected_concepts=["वाष्प", "बादल"],
        source_references=[3],
        evidence="वाष्प ठंडी होकर बूंदों में बदल जाती है और उससे बादल बन जाते हैं।",
        evidence_index=2,
    )
    matched = grounded_questions([question], [chunk], candidates=candidates)
    assert len(matched) == 1
    saved, source = matched[0]
    assert source.page_start == 3
    assert saved.evidence == candidates[1][1]
    assert saved.evidence in text


def test_unsupported_connection_cannot_be_accepted():
    from app.models import ConceptRelationship
    from app.routes.learning import valid_link

    rel = ConceptRelationship(
        from_concept_id="a",
        to_concept_id="b",
        evidence={"terms": ["golden", "key"], "phrase": "golden key"},
    )
    cards = {
        "a": {"book_id": "one", "page": 7, "evidence": "a tiny golden key"},
        "b": {"book_id": "one", "page": 10, "evidence": "the little golden key"},
    }
    assert valid_link(rel, cards)
    cards["b"]["evidence"] = "the little silver key"
    assert not valid_link(rel, cards)


def test_cross_book_matches_are_page_backed_and_do_not_create_reviews(client: TestClient):
    headers = register(client, "comparison@example.com")
    texts = [
        "The morning was bright. We visited the British Museum on a school trip to see the coins.",
        "It was raining. The curator of the British Museum opened the reading room for us.",
    ]
    for i, text in enumerate(texts):
        with fitz.open() as doc:
            doc.new_page().insert_textbox(fitz.Rect(30, 30, 550, 800), text)
            response = client.post(
                "/api/v1/books/upload",
                headers=headers,
                files={"file": (f"guide{i}.pdf", doc.tobytes(), "application/pdf")},
            )
            assert response.status_code == 201
    path = "/api/v1/knowledge-graph"
    assert len(client.post(path + "/propose", headers=headers).json()["proposed"]) == 1
    assert not client.post(path + "/propose", headers=headers).json()["proposed"]
    graph = client.get(path, headers=headers).json()
    assert len(graph["edges"]) == 1
    edge = graph["edges"][0]
    assert edge["evidence"]["phrase"] == "british museum"
    assert len({n["book_id"] for n in graph["nodes"]}) == 2
    for node in graph["nodes"]:
        assert node["page"] == 1
        assert node["evidence"] in texts[int(node["book_title"][-1])]
        assert node["library"] and not node["next_review_at"]
    assert (
        client.patch(
            path + "/relationships/" + edge["id"], headers=headers, json={"status": "accepted"}
        ).status_code
        == 200
    )
    assert not client.get("/api/v1/memory/due", headers=headers).json()["due"]

    from app.db.session import SessionLocal
    from app.models import ConceptRelationship

    with SessionLocal() as db:
        db.get(ConceptRelationship, edge["id"]).evidence = {"similarity": 0.9}
        db.commit()
    (restored,) = client.get(path, headers=headers).json()["edges"]
    assert restored["id"] == edge["id"] and restored["status"] == "accepted"
    assert restored["evidence"]["phrase"] == "british museum"


def test_cross_user_access_is_denied(client: TestClient):
    owner = register(client, "owner@example.com")
    other = register(client, "other@example.com")
    upload = client.post(
        "/api/v1/books/upload",
        files={"file": ("memory.pdf", io.BytesIO(make_pdf_bytes()), "application/pdf")},
        headers=owner,
    )
    book_id = upload.json()["id"]
    assert client.get(f"/api/v1/books/{book_id}", headers=other).status_code == 404
    assert client.get(f"/api/v1/books/{book_id}/pages/1", headers=other).status_code == 404
    assert (
        client.post(
            "/api/v1/tutor/explain",
            headers=other,
            json={"book_id": book_id, "page": 1, "text": "Memory"},
        ).status_code
        == 404
    )
    assert client.get("/api/v1/books/" + book_id + "/chapters", headers=other).status_code == 404


def test_non_pdf_rejected_and_unauthenticated_blocked(client: TestClient):
    headers = register(client, "reject@example.com")
    bad = client.post(
        "/api/v1/books/upload",
        files={"file": ("notes.txt", io.BytesIO(b"hello"), "text/plain")},
        headers=headers,
    )
    assert bad.status_code == 400
    assert client.get("/api/v1/books").status_code == 401
    assert client.get("/api/v1/health/ready").status_code == 200


def test_deleted_account_cannot_be_recreated_by_old_token(client: TestClient):
    from app.core.config import get_settings

    headers = register(client, "deleted@example.com")
    storage = get_settings().storage_dir
    before = set(storage.glob("*.pdf"))
    upload = client.post(
        "/api/v1/books/upload",
        files={"file": ("text.pdf", make_pdf_bytes(), "application/pdf")},
        headers=headers,
    )
    assert upload.status_code == 201
    assert len(set(storage.glob("*.pdf")) - before) == 1
    assert client.delete("/api/v1/me", headers=headers).status_code == 204
    assert set(storage.glob("*.pdf")) == before
    assert client.get("/api/v1/me", headers=headers).status_code == 401


def test_logout_only_revokes_current_session(client: TestClient):
    email = "logout@example.com"
    headers = register(client, email)
    other = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "password123"}
    ).json()
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/v1/me", headers=headers).status_code == 401
    assert client.get(
        "/api/v1/me", headers={"Authorization": "Bearer " + other["access_token"]}
    ).is_success
    with client.websocket_connect(
        "/api/v1/voice/stream?token=" + headers["Authorization"][7:]
    ) as ws:
        assert ws.receive()["code"] == 4401


def test_reading_progress_does_not_rewind(client: TestClient):
    headers = register(client, "timer@example.com")
    book = client.post(
        "/api/v1/books/upload",
        headers=headers,
        files={"file": ("text.pdf", make_pdf_bytes(), "application/pdf")},
    ).json()
    path = "/api/v1/reading/sessions"
    session = client.post(path, headers=headers, json={"book_id": book["id"]}).json()
    url = f"{path}/{session['id']}"
    assert client.patch(
        url, headers=headers, json={"minutes": 1.2, "pages_read": 2, "page": 1}
    ).is_success
    stale = client.patch(url, headers=headers, json={"minutes": 0.2, "pages_read": 1}).json()
    assert stale["minutes"] == 1.2 and stale["pages_read"] == 2
    for invalid in ({"page": 2}, {"minutes": -1}, {"pages_read": -2}):
        assert client.patch(url, headers=headers, json=invalid).status_code == 422
    dashboard = client.get("/api/v1/dashboard/overview", headers=headers).json()
    assert dashboard["minutes_today"] == 1.2 and dashboard["goal_minutes"] == 20


def test_concurrent_page_turns_keep_latest_position(client: TestClient):
    from concurrent.futures import ThreadPoolExecutor

    headers = register(client, "turns@example.com")
    with fitz.open(stream=make_pdf_bytes(), filetype="pdf") as doc:
        doc.new_page()
        book = client.post(
            "/api/v1/books/upload",
            headers=headers,
            files={"file": ("two.pdf", doc.tobytes(), "application/pdf")},
        ).json()
    path = "/api/v1/reading/sessions"
    session = client.post(path, headers=headers, json={"book_id": book["id"]}).json()
    url = f"{path}/{session['id']}"

    def turn(count):
        data = {"pages_read": count, "page": 2 if count == 6 else 1, "minutes": count}
        assert client.patch(url, headers=headers, json=data).is_success

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(turn, [1, 2, 6, 5, 4, 3]))
    saved = client.patch(url, headers=headers, json={"ended": True}).json()
    assert saved["pages_read"] == saved["minutes"] == 6
    assert (
        client.get(f"/api/v1/books/{book['id']}", headers=headers).json()["progress"]["page"] == 2
    )


def test_production_requires_private_secret():
    from app.core.config import Settings

    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        Settings(
            app_env="production",
            ai_provider_mode="live",
            jwt_secret="dev-only-change-me-in-production",
        )


def test_follow_up_does_not_count_as_second_review(client: TestClient, monkeypatch):
    from app.routes import learning
    from app.services.learning.engine import EvaluationResult

    headers = register(client, "follow@example.com")
    book = client.post(
        "/api/v1/books/upload",
        files={"file": ("text.pdf", make_pdf_bytes(), "application/pdf")},
        headers=headers,
    ).json()
    session = client.post(
        "/api/v1/learning/sessions", json={"book_id": book["id"]}, headers=headers
    ).json()
    path = f"/api/v1/learning/sessions/{session['id']}/answers"
    monkeypatch.setattr(
        learning,
        "evaluate_answer",
        lambda *a, **kw: EvaluationResult(
            confidence="medium",
            score=55,
            missing_concepts=["retrieval"],
            next_action="ask_follow_up",
        ),
    )
    answer = {
        "question_id": session["questions"][0]["id"],
        "answer_text": "We recall it",
        "idempotency_key": "retry",
    }
    first = client.post(path, json=answer, headers=headers).json()
    assert first["scheduled_revisions"]
    assert len(first["scheduled_revisions"]) == 1
    upcoming = client.get("/api/v1/memory/due", headers=headers).json()
    item = (upcoming["due"] + upcoming["upcoming"])[0]
    assert item["concept"]["name"] == session["questions"][0]["prompt"]
    assert item["concept"]["page"] == 1
    follow = first["follow_up_question"]
    detail = f"/api/v1/learning/sessions/{session['id']}"
    resumed = client.get(detail, headers=headers).json()
    assert resumed["answers"][0]["text"] == "We recall it"
    assert (
        next(q for q in resumed["questions"] if q["id"] == follow["id"])["parent_id"]
        == answer["question_id"]
    )
    assert client.get(detail, headers=register(client, "outsider@example.com")).status_code == 404
    history = client.get("/api/v1/learning/sessions", headers=headers).json()[0]
    assert history["answered"] == 1 and history["total"] == len(session["questions"]) + 1
    assert client.post(path, json=answer, headers=headers).json()["follow_up_question"] == follow
    second = client.post(
        path,
        json={"question_id": follow["id"], "answer_text": "Recall from memory"},
        headers=headers,
    ).json()
    assert second["scheduled_revisions"] == []
    assert second["follow_up_question"] is None


def test_vision_failure_retry_and_duplicate_worker(client, monkeypatch):
    from dataclasses import replace

    from app.db.session import SessionLocal
    from app.models import Book, ProcessingJob
    from app.services.documents import pdf
    from app.services.sarvam import client as sarvam

    headers = register(client, "vision@example.com")
    settings = replace(pdf.get_settings(), ai_provider_mode="live")
    monkeypatch.setattr(pdf, "get_settings", lambda: settings)
    calls = []

    def parse(data, language, count):
        calls.append((language, count))
        if len(calls) == 1:
            raise sarvam.SarvamUnavailable("Vision unavailable")
        return ["Chapter 1 Vision result"]

    monkeypatch.setattr(sarvam.get_sarvam_client(), "parse_document", parse)
    # A blank page has no text layer, so live mode sends it to Vision.
    blank = fitz.open()
    blank.new_page()
    upload = client.post(
        "/api/v1/books/upload?language=hi-IN",
        headers=headers,
        files={"file": ("sample.pdf", blank.tobytes(), "application/pdf")},
    )
    assert upload.status_code == 201
    book_id = upload.json()["id"]
    url = f"/api/v1/books/{book_id}"
    assert client.get(url + "/status", headers=headers).json()["job_status"] == "failed"
    assert client.get(url + "/pages/1", headers=headers).status_code == 404
    retry = client.post(url + "/retry", headers=headers)
    assert retry.status_code == 202
    page = client.get(url + "/pages/1", headers=headers).json()
    assert page["text"] == "Chapter 1 Vision result"
    assert not page["needs_ocr"]
    with SessionLocal() as db:
        job = db.get(ProcessingJob, retry.json()["job_id"])
        assert job.status == "completed" and job.attempts == 1
        pdf.process_book(db, db.get(Book, book_id), job)
    assert client.post(url + "/retry", headers=headers).status_code == 409
    assert calls == [("hi-IN", 1), ("hi-IN", 1)]


def test_dictation_is_private_and_unsaved(client, monkeypatch):
    from sqlalchemy import select

    from app.db.session import SessionLocal
    from app.models import VoiceSession
    from app.services.sarvam.client import get_sarvam_client

    headers = register(client, "dictate@example.com")
    user_id = client.get("/api/v1/me", headers=headers).json()["id"]
    url = "/api/v1/voice/dictate?purpose=note"
    files = {"file": ("note.webm", b"sample", "audio/webm")}
    assert client.post(url, files=files).status_code == 401
    assert client.post(url, headers=headers, files={"file": ("empty", b"")}).status_code == 400
    assert client.post(url, headers=headers, files=files).json()["ai_mode"] == "mock"
    monkeypatch.setattr(
        get_sarvam_client(), "dictate", lambda audio, purpose: ("draft " + purpose, True)
    )
    data = client.post(url, headers=headers, files=files).json()
    assert data["degraded"] and data["text"] == "draft note"
    with SessionLocal() as db:
        assert db.scalar(select(VoiceSession).where(VoiceSession.user_id == user_id)) is None
    graded = client.post("/api/v1/voice/transcribe", headers=headers, files=files)
    assert graded.json()["transcript"].startswith("[mock transcript")


def test_hosted_search_upgrade_and_rollback(client, monkeypatch):
    from dataclasses import replace

    from sqlalchemy import select

    from app.db.session import SessionLocal
    from app.models import DocumentChunk
    from app.routes import books
    from app.services.retrieval import embeddings, retrieval
    from app.services.sarvam.client import SarvamUnavailable, get_sarvam_client

    owner = register(client, "search-owner@example.com")
    other = register(client, "search-other@example.com")
    uid = client.get("/api/v1/me", headers=owner).json()["id"]
    book = client.post(
        "/api/v1/books", headers=owner, json={"title": "First", "text": "ice"}
    ).json()
    url = "/api/v1/books/" + book["id"]
    assert (
        client.post(
            url + "/chunks/manual", headers=owner, json={"text": "heat", "page": 2}
        ).status_code
        == 201
    )
    assert client.post(url + "/reindex", headers=owner).status_code == 409
    settings = replace(books.get_settings(), ai_provider_mode="live")
    for module in (books, embeddings, retrieval):
        monkeypatch.setattr(module, "get_settings", lambda: settings)
    calls = []

    def fail(texts, **kwargs):
        calls.append(texts)
        raise SarvamUnavailable("offline")

    provider = get_sarvam_client()
    monkeypatch.setattr(provider, "embeddings", fail)
    assert client.get(url, headers=owner).json()["can_reindex"]
    assert client.post(url + "/reindex", headers=other).status_code == 404
    with SessionLocal() as db:
        assert retrieval.retrieve(db, uid, "heat", book_id=book["id"])[0].page_start == 2
    assert not calls
    # Reindex runs in the background now: the provider failure is swallowed by
    # the job (old index intact), so the request returns 202 queued instead of 502.
    reindex_response = client.post(url + "/reindex", headers=owner)
    assert reindex_response.status_code == 202
    assert reindex_response.json()["queued"] is True
    assert client.get(url, headers=owner).json()["can_reindex"]
    payload = {"title": "Second", "text": "heat"}
    assert client.post("/api/v1/books", headers=owner, json=payload).status_code == 502
    assert len(client.get("/api/v1/books", headers=owner).json()) == 1

    def vectors(texts, *, query=False):
        return [([1, 0] if t == "ice" else [0, 1]) + [0] * 766 for t in texts]

    monkeypatch.setattr(provider, "embeddings", vectors)
    assert client.post(url + "/reindex", headers=owner).json()["indexed"] == 2
    assert not client.get(url, headers=owner).json()["can_reindex"]
    assert client.post(url + "/reindex", headers=owner).json() == {"indexed": 0, "queued": False}
    book2 = client.post("/api/v1/books", headers=owner, json=payload)
    assert book2.status_code == 201
    with SessionLocal() as db:
        assert (
            len(
                db.scalar(
                    select(DocumentChunk.embedding).where(
                        DocumentChunk.book_id == book2.json()["id"]
                    )
                )
            )
            == 768
        )
        assert retrieval.retrieve(db, uid, "warmth", book_id=book["id"])[0].page_start == 2
    monkeypatch.setattr(provider, "embeddings", fail)
    # A fresh question misses the query-vector cache, so the provider failure
    # must still surface as 502 (the cached "warmth" vector would succeed).
    assert (
        client.post(
            "/api/v1/tutor/ask",
            headers=owner,
            json={"book_id": book["id"], "question": "frostbite"},
        ).status_code
        == 502
    )
