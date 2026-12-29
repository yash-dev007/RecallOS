[Guide](Guide.md) / API reference

# How the website talks to the server

An API is a set of requests the website can make. **GET** reads data, **POST** submits work, **PATCH** changes part of a record and **DELETE** removes it. Replace braces with the ID returned by an earlier request.

The local base is `http://127.0.0.1:8000/api/v1`. See [interactive documentation](http://127.0.0.1:8000/docs) or [OpenAPI JSON](http://127.0.0.1:8000/openapi.json) while the server runs. The tables give the main inputs and results. [Request schemas](../apps/api/app/schemas.py) give exact field types and defaults.

Use JSON for HTTP request bodies unless the row specifies a file. Send `Authorization: Bearer <access_token>` on protected HTTP requests. Registration, login, both health checks, upload limits and the public landing sample are unauthenticated. The WebSocket uses a query token instead of the HTTP header. Auth and profile responses are `Cache-Control: no-store`; auth failures return `WWW-Authenticate: Bearer`.

## Account and status

| Request | Input → result |
|---|---|
| `GET /health/live` | Process status and AI mode |
| `GET /health/ready` | Database check, status, mode and mock notice |
| `POST /auth/register` | Email, password of 8–128 characters and optional display name (max 120) → token and user. Throttled per IP. Duplicate emails return a generic 409. |
| `POST /auth/login` | Email and password (max 128) → token and user. 10 failed attempts per IP+email / 15 min and 40 per IP / 15 min return 429 with `Retry-After`. |
| `POST /auth/logout` | Revoke this token → 204 |
| `GET /me` | Current profile and preferences |
| `PATCH /me/preferences` | Changed fields such as `explanation_language`, `timezone`, `tts_speaker` (Aparna voice id) or `daily_goal_minutes` (5–240) → updated profile |
| `DELETE /me` | Delete the current local account and its study data → 204 |

## Upload limits

| Request | Input → result |
|---|---|
| `GET /upload-limits` | Public: `max_upload_mb` (default 100), `max_pdf_pages` (default 1500), `direct_upload_threshold_mb` (4) and `direct_upload_enabled`. The library displays these and pre-checks file size. |

## Library and reader

| Request | Input → result |
|---|---|
| `GET /books` | Optional query `q` searches title or author → owned books |
| `POST /books` | Title, optional author, category, language and `text` → book record. With `text`, page 1 and its search index are saved in the same transaction. Use a distinct notes title. |
| `POST /books/upload` | Multipart `file` (up to `MAX_UPLOAD_MB`, default 100 MB), optional `language` query: one of the 11 supported codes or `indic` (default `en-IN`) → book awaiting processing. Use the presigned direct-upload pair below for files over 4 MB on serverless hosts. |
| `POST /books/upload-url` | `filename` ending in `.pdf` → presigned `url`, storage `key` and `expires_in` (requires object storage; 503 if not configured) |
| `POST /books/upload-complete` | `key`, `filename`, `language` → downloads and validates the stored PDF (magic bytes, size limit, duplicate hash) and queues processing |
| `GET /books/{book_id}` | Book, saved progress and `can_reindex` for ready books with local passage vectors in live mode |
| `POST /books/{book_id}/reindex` | Owner only, no body. Sends local passages for hosted indexing and returns the number updated in `indexed`. Returns 409 outside live mode or before the book is ready. A provider failure returns 502 and leaves the old index intact. |
| `DELETE /books/{book_id}` | Delete the book and associated records → 204 |
| `GET /books/{book_id}/status` | Book status, error, page count and latest job status |
| `POST /books/{book_id}/retry` | Failed PDF or legacy OCR-required PDF (409 for other states) → queued job ID and status, 202 |
| `GET /books/{book_id}/chapters` | Ordered chapters with page ranges |
| `GET /books/{book_id}/pages/{page}` | Page number starting at 1 → text, chapter, OCR flag and total pages |
| `POST /books/{book_id}/chunks/manual` | Text and optional page → indexed book. Repeated calls can append chunks. |
| `POST /reading/sessions` | `book_id` → reading session ID |
| `PATCH /reading/sessions/{session_id}` | Cumulative `pages_read`, `minutes`, current `page` or `ended` → recorded counts |
| `POST /annotations` | `book_id`, `kind` (bookmark, highlight or note), page, quoted text or body → annotation |
| `GET /books/{book_id}/annotations` | Saved annotations |
| `DELETE /annotations/{annotation_id}` | Remove one annotation → 204 |

## Tutor, speech and tests

| Request | Input → result |
|---|---|
| `POST /tutor/{mode}` | Text (max 20,000 chars) or book ID, optional question (max 2,000), page, chapter and language → reply, source references and AI mode. Modes are explain, simplify, translate, example, ask and discuss. `ask` requires a non-empty question. Inline `[page N]` markers are stripped from replies; sources are returned separately. |
| `POST /voice/speak` | JSON with `text` (1–20,000 chars), optional `language` (default `mr-IN`) and optional `speaker` → one `audio/wav` response in live mode or JSON with `mode: "browser_tts_fallback"` in mock mode. Burst limit 3 / 10 s and 20 / 5 min per account; identical text/language/voice is served from an LRU cache (`X-TTS-Cache: hit`) without consuming quota. |
| `POST /voice/sample` | Public landing sample: JSON `{ "language": "en-IN" }` → cached Bulbul WAV for the fixed whale passage, or `browser_tts_fallback` JSON in mock/unavailable mode |
| `POST /voice/dictate?purpose=note` | Required query `purpose` is `note` or `question`. Multipart audio `file` up to 10,000,000 bytes and 30 seconds → `text`, `degraded` and `ai_mode`. Empty text means no speech detected. Throttled 4 / 15 s and 30 / 10 min per account. |
| `POST /voice/transcribe` | Multipart `file` and optional `language` query → editable Brain Test transcript. Throttled 6 / 15 s and 40 / 10 min per account. |
| `WS /voice/stream` | Token and optional language in query, binary chunks then end message → [buffered transcription](sarvam-integration.md). Shares the STT limits; empty streams are rejected. |
| `POST /learning/sessions` | `book_id`, optional `chapter_id` (must belong to the book) and `question_count` (default 5, 1–20) → test and questions |
| `GET /learning/sessions` | Latest 20 tests or all matching a `book_id` query, including progress |
| `GET /learning/sessions/{session_id}` | Questions and submitted work for review or resumption |
| `POST /learning/sessions/{session_id}/answers` | `question_id`, `answer_text` (max 20,000), optional `transcript`, `parent_question_id` and `idempotency_key` (max 128) → evaluation, possible follow-up and scheduled reviews |

The [speech client](sarvam-integration.md#read-aloud-with-bulbul-v4-pro) splits longer passages on the server. Send the full passage once. A live provider failure returns HTTP 502 with `Speech generation failed`. The browser can keep displaying the text. `429` responses include `Retry-After`.

Every `language` field above (book, explanation, answer, tutor, speech and transcription) accepts only the 11 supported codes — `en-IN`, `bn-IN`, `gu-IN`, `hi-IN`, `kn-IN`, `ml-IN`, `mr-IN`, `od-IN`, `pa-IN`, `ta-IN`, `te-IN` — and returns HTTP 422 otherwise. Defaults are `en-IN` for books and PDF upload, `mr-IN` for tutor, speech and transcription. PDF upload additionally accepts `indic`.

## Try one answer

This example calls the API directly through FastAPI’s test client. The [test configuration](../apps/api/tests/conftest.py) points it at temporary SQLite and PDF storage and forces mock mode. You can run it without starting either server. From `apps/api` in PowerShell, install the development dependencies and paste the entire block.

```powershell
uv sync --locked --extra dev
@'
import tests.conftest  # Select isolated settings before importing the app.
from fastapi.testclient import TestClient
from app.main import app

with TestClient(app, base_url="http://testserver/api/v1/") as client:
    def post(path, **body):
        response = client.post(path, json=body)
        response.raise_for_status()
        return response.json()

    user = post("auth/register", email="reader@example.org", password="demo-only-123")
    client.headers["Authorization"] = "Bearer " + user["access_token"]
    book = post("books", title="The water cycle")
    post(f"books/{book['id']}/chunks/manual",
         text="The sun warms water in lakes and causes evaporation into the air.")
    test = post("learning/sessions", book_id=book["id"])
    question = test["questions"][0]
    print(question["prompt"])
    path = f"learning/sessions/{test['id']}/answers"
    body = dict(question_id=question["id"], answer_text="evaporation",
                idempotency_key="water-cycle-attempt-1")
    result = post(path, **body)
    assert result["evaluation"]["score"] == 100
    assert result["scheduled_revisions"][0]["interval_days"] == 1
    assert post(path, **body)["duplicate"] is True
    assert len(client.get("memory/history").json()) == 1
    print("Score 100. Review in one day. Retry counted once.")
'@ | uv run --no-sync python -
```

The final line confirms that submitting the same answer twice created one review. The example uses sample credentials only in the temporary test database.

### JSON for an existing session

After creating a test, use its ID in the answers path. Substitute the returned question ID. Reuse the same `idempotency_key` only when retrying that submission.

```json
{
  "question_id": "replace-with-question-id",
  "answer_text": "evaporation",
  "idempotency_key": "water-cycle-attempt-1"
}
```

Read `evaluation.score` and `evaluation.confidence` together. An empty `scheduled_revisions` list can be correct for a follow-up, uncertain result or repeated submission.

## Reviews, connections and reports

| Request | Input → result |
|---|---|
| `GET /memory/due` | Due, upcoming and daily challenge lists |
| `POST /memory/review` | `concept_id`, `score` out of 100 and optional `source` and `expected_version` → updated schedule. This changes the calendar immediately, even for an early review. |
| `GET /memory/history` | Latest 100 review decisions |
| `GET /memory/concepts` | Study cards |
| `GET /knowledge-graph` | Concepts with sources and supported proposed or accepted links |
| `POST /knowledge-graph/propose` | Search for shared evidence → proposed links |
| `PATCH /knowledge-graph/relationships/{rel_id}` | `status` of `accepted` or `rejected` → decision |
| `GET /dashboard/overview` | Due count, resume suggestions, scores, goals and weak concepts |
| `GET /dashboard/reading-statistics` | Time by day, total pages and sessions |
| `GET /dashboard/retention-statistics` | Answer count, average, score bands and recent reviews |

## When a request fails

Check the response's `detail` field. **400** usually means missing or unsuitable content. **401** requires sign-in. **404** can mean a missing item or another reader's item. **409** covers conflicts such as a duplicate PDF or stale schedule version. **413** means the upload exceeds `MAX_UPLOAD_MB` (the message includes the MB limit). **422** indicates invalid fields, oversized inputs or page bounds. **429** means a rate limit was hit; wait for `Retry-After` seconds. **502** can mean a provider error or no usable question evidence (provider details are not leaked). For processing failures after upload, read the book status separately.
