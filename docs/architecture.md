[Guide](Guide.md) / Architecture

# How a book becomes a review

The browser shows the lesson. One Python application manages books, tests and review dates. It keeps the original PDF on disk and the searchable text and study history in a database. In live mode it asks Sarvam for language and speech work.

```mermaid
flowchart TD
    U[Reader] --> W[Next.js web app]
    W <-->|Requests and replies| A[FastAPI server]
    A -->|Save upload| F[(PDF files)]
    F -->|Read file| P[PDF processing]
    A -->|Start job| P
    P --> D[(SQL database)]
    A <--> D
    A --> L[Tutor and Brain Test]
    L -->|Mock mode| M[Local responses]
    L -->|Live mode| S[Sarvam services]
    P -->|Every PDF page in live mode| S
    L --> R[Python review rules]
    R --> D
```

The boxes inside the server describe jobs done by the same application. They share the same database and can run together on a laptop. The browser never needs the Sarvam key. The server also handles sign-in, permissions and private data.

## What happens during an upload?

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant P as PDF processor
    participant V as Sarvam Vision
    participant D as Database
    B->>A: Send a PDF and its language
    A->>A: Check file and save a copy
    A->>D: Save book and queued job
    A-->>B: Return book ID
    A->>P: Start background work
    P->>P: Validate PDF and read bookmarks
    alt Live mode
        loop Up to 20 pages per batch
            P->>V: Submit batch and poll job status
            V-->>P: Return numbered pages and text blocks or an error
        end
    else Mock mode
        P->>P: Extract text locally with PyMuPDF
    end
    alt Processing succeeded
        P->>D: Save chapters, pages and search data and mark ready
    else Processing failed
        P->>D: Record failure for retry
    end
    B->>A: Check book status
    A-->>B: Show current status
```

Files over 4 MB skip the API request body on serverless hosts: the browser asks for a presigned URL, PUTs the PDF directly to object storage, then calls `/books/upload-complete`, where the server downloads and validates it (size limit 100 MB, `%PDF-` signature, duplicate hash) before queueing processing. The active limits come from `GET /api/v1/upload-limits` and are displayed in the Library.

A successful upload means the server accepted the file. In live mode, a partial Vision job or missing page stops indexing. Retrying sends the entire PDF again and may use more credits. In mock mode, a scan can have no searchable text even when the book is ready. Pasted notes bypass PDF processing.

## What happens when Mira answers?

1. The server chooses passages from her book or chapter. It checks each initial quotation against the text and saves the matching page.
2. The browser shows the prompt. Mira types or edits a transcript.
3. The server checks that the question belongs to her test. The evaluator returns a score, feedback and a confidence level.
4. For an eligible answer, Python calculates a review date. The server saves the answer and any schedule changes together.
5. The dashboard reads the saved records. Mira can leave and return without asking the model to regenerate the test.

## What can run independently?

| If this is unavailable | What the reader can still do |
|---|---|
| Microphone | Type an answer |
| Live language service | Open stored text, make notes and rate existing reviews. New live AI requests may fail. |
| Original file | Read already extracted text if the database is available. Reprocessing needs the file. |
| Database | The server can report that it is running. Account and study operations depend on the database. |

The normal local setup uses FastAPI background tasks. A [separate worker](../apps/api/app/workers/run_worker.py) can poll the same job table. See [deployment](deployment.md) before running both.

[Frontend](frontend.md) · [Backend](backend.md) · [Storage](database.md)
