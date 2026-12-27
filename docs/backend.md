[Guide](Guide.md) / Backend

# What the server does

The backend is a Python program built with FastAPI. It checks who is making a request, finds the right book, runs the requested work and saves the result. The same server supports the reader, tutor, tests and dashboard.

## Follow a PDF

```mermaid
flowchart TD
    U[Receive file] --> V{Valid and new?}
    V -->|No| X[Return a reason]
    V -->|Yes| S[Store PDF and queue job]
    S --> P{Validate PDF and choose mode}
    P -->|Live| A[Parse every page with Vision]
    P -->|Mock| M[Read local text]
    M --> I[Index text]
    A -->|Complete| I
    A -->|Incomplete| F
    I --> R[Ready]
    P -->|Cannot open or exceeds page limit| F[Failed]
```

1. **Acceptance.** The default size limit is 100 MB. The API checks the `%PDF-` signature and a SHA-256 file fingerprint against this owner’s books. It saves the file under a generated name, records the book and queues processing.
2. **Extraction.** PyMuPDF validates the PDF, reads metadata and bookmarks and splits live uploads into batches. Password-protected files and books over 1,500 pages fail during processing. The processor first uses the table of contents, then numbered chapter, part or section headings, then roughly 20-page sections.
3. **Scans.** In mock mode PyMuPDF reads text and flags pages with fewer than 40 trimmed characters. In live mode Vision reads every page before chapter detection. A failed batch stops the job.
4. **Search.** Each page is split into pieces of up to 600 whitespace-separated words with 80 words of overlap. The overlap keeps context near a boundary. Each piece gets a numeric representation for [search](models.md).
5. **Result.** A successful upload moves through `uploaded` → `processing` → `indexing` → `ready`. An error can lead to `failed`. In mock mode the page flag `needs_ocr` identifies sparse text. Check the actual page before relying on a scan.

**Typed and dictated notes** skip PDF processing. The library sends the edited text and title together. The API creates the book, first page and search index in one transaction. An indexing failure leaves the text in the form for retry. Choose **Whole book** for these notes because they have no chapters.

## Follow an answer

- The API looks up the signed-in learner’s test and checks that the question belongs to it.
- Retries return the first saved evaluation with `duplicate: true` and no new review dates, including concurrent requests and requests without a retry key. After provider calls finish, a database write lock and a second lookup prevent duplicate writes. Overlapping requests may perform redundant AI calls, but save only one answer and follow-up. Start a new test to answer the material again.
- It evaluates the submitted text, falling back to the transcript if needed. An empty answer is rejected. Only a server-generated follow-up can refer to an earlier question.
- It saves the answer, any follow-up and eligible review changes together. The test becomes complete when every question, including follow-ups, has an answer.

Manual and Brain Test reviews coordinate through a database lock on the concept before reading or creating its schedule. A stale `expected_version` returns HTTP 409, including overlapping requests. The schedule and history still commit together.

## Find the implementation

| Responsibility | Start here |
|---|---|
| Startup, browser origins and health | [main.py](../apps/api/app/main.py) |
| Settings, passwords and signed tokens | [config.py](../apps/api/app/core/config.py) · [security.py](../apps/api/app/core/security.py) |
| Request fields and returned records | [schemas.py](../apps/api/app/schemas.py) · [serializers.py](../apps/api/app/services/serializers.py) |
| Account, library, tutor and learning requests | [auth.py](../apps/api/app/routes/auth.py) · [books.py](../apps/api/app/routes/books.py) · [tutor.py](../apps/api/app/routes/tutor.py) · [learning.py](../apps/api/app/routes/learning.py) |
| Extraction and optional job polling | [pdf.py](../apps/api/app/services/documents/pdf.py) · [run_worker.py](../apps/api/app/workers/run_worker.py) |

[API routes and examples](api.md) · [Database](database.md) · [Troubleshooting](deployment.md)
