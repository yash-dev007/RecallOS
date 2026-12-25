[Guide](Guide.md) / Database

# Where the information lives

Think of a book on a shelf and an index beside it. The PDF is the book. The database is the index, plus a copy of the readable text, the learner’s notebook and the calendar of reviews.

| Location with local defaults | Contents |
|---|---|
| `apps/api/data/books/` | Original PDFs under generated filenames. The book record holds the path. Pasted notes need no PDF. |
| `apps/api/recallos.db` | SQLite database with the 24 tables described below. PostgreSQL can replace SQLite through `DATABASE_URL`. |
| Browser local storage | Sign-in token. The server holds the saved study history. |

These file paths assume the API runs from `apps/api`. **Back up the database and the files together.** A database copy contains readable passages even without the PDFs.

## How to read the diagrams

Follow an arrow from a record to the records that refer to it. One book can have many pages. Each page belongs to one book. A chapter is optional, so pasted notes can still appear in the reader. The diagrams show the main links. A dotted line means the reference may be empty. The tables below use the actual database names.

### 1. People, books and reading

```mermaid
flowchart TD
    P[profiles] -->|at most one| U[user_preferences]
    P -->|owns| B[books]
    B --> C[book_chapters]
    B --> T[book_pages]
    B --> D[document_chunks]
    C -. optional .-> T
    C -. optional .-> D
    B --> J[processing_jobs]
    B --> G[reading_progress]
    B --> R[reading_sessions]
    B --> A[annotations]
```

| Table | What one row means |
|---|---|
| `profiles` | An account with unique email, display name and optional password hash |
| `user_preferences` | One reader’s languages, voice, time zone, daily goal and onboarding status |
| `revoked_sessions` | A signed-out token’s digest and expiry. It has no profile link. |
| `books` | Owner, title, author, category, language, file path, content fingerprint, counts and processing status |
| `processing_jobs` | A processing request with status, attempt count and error detail |
| `book_chapters` | An ordered section with first and last page numbers |
| `book_pages` | Extracted text and a flag for image-to-text processing. Page numbers are unique within a book. |
| `document_chunks` | A passage with its owner, book, optional chapter, page range, order, size and JSON vector. Local vectors have 384 values and hosted vectors have 768. The [upgrade](models.md#how-search-works) needs no schema change. |
| `reading_progress` | One reader’s saved page and percentage for one book |
| `reading_sessions` | One visit, including start, end, minutes and pages read |
| `annotations` | A bookmark, highlight or note with a page, quotation, body and color |

A PDF fingerprint is computed from the file bytes. A manual book uses a key derived from its title. The database requires a unique owner and fingerprint pair. Renaming an identical PDF does not create a second copy for that reader. Give each manual book a distinct title.

### 2. Questions, evidence and dates

```mermaid
flowchart TD
    B[books] --> S[learning_sessions]
    K[book_chapters] -. optional .-> S
    S --> Q[learning_questions]
    S --> A[learning_answers]
    Q --> A
    Q --> J[question_concepts]
    C[concepts] --> J
    C --> E[concept_sources]
    B --> E
    D[document_chunks] -. optional .-> E
    C --> R[revision_schedule]
    R --> H[revision_history]
    C -->|from and to| L[concept_relationships]
```

| Table | What one row means |
|---|---|
| `learning_sessions` | A test for a reader, book and optional chapter, with its status and question count |
| `learning_questions` | A prompt, type, difficulty, expected ideas, concept IDs, grading guide, evidence, page references, prompt version and model |
| `learning_answers` | One submission with answer text, transcript, evaluation, score and follow-up information |
| `concepts` | A study item with a name, summary and search representation. New test items use a book-specific normalized prompt. |
| `question_concepts` | A link between a question and a concept. This allows either to appear in more than one pairing. |
| `concept_sources` | The evidence connecting a concept to a book and optionally a particular chunk |
| `revision_schedule` | The current next date, interval, difficulty adjustment, successes, lapses, last rating and version for a reader and concept |
| `revision_history` | One calendar change, including its score, rating, interval, next date and origin |
| `concept_relationships` | A directed link between two concepts, with evidence, explanation and proposed, accepted or rejected status |

**Example.** Mira answers the evaporation question. Its saved quotation points to page 1 through the source record. Her answer gets its own row. A confident initial answer creates one schedule and a history entry. When she rates it tomorrow, that schedule changes and another history entry preserves the new decision.

### 3. Tutor and speech

| Table | What one row means |
|---|---|
| `conversations` | A tutor request with learner, optional book, mode and language |
| `conversation_messages` | One side of the exchange, linked to its conversation, with text and source references |
| `voice_sessions` | A transcription event with language and transcript. The schema has a duration field and no raw recording field. |
| `ai_usage_events` | Capability, mode, success and latency. The model field currently records the configured chat model even for speech calls. |

## Rules that protect consistency

- Most records use generated UUID strings and creation/update timestamps. Revocations use the token digest as the primary key.
- A foreign key links a child to its parent. For example, `book_pages.book_id` points to `books.id`. SQLite connections explicitly enable these checks. Some fields, including many `user_id` values and `conversations.book_id`, are plain IDs. The API must check ownership and clean these up.
- Deleting a book cascades to pages, chunks, sessions, annotations and jobs. Removing a chapter can leave its pages with an empty chapter reference. [Deletion details](privacy.md) cover concepts and conversations.
- A reader and concept can have only one schedule. History links to that schedule. A submitted answer and its resulting schedule changes commit together.
- JSON fields store variable-length information such as evaluations, quotations inside rubrics and lists of search numbers. Search currently runs in Python. Native pgvector search would require a schema change, vector backfill and a different ranking query.

## Maintaining the schema

[SQLAlchemy models](../apps/api/app/models.py) define columns and relationships. [Startup](../apps/api/app/db/session.py) creates missing tables. It cannot upgrade existing columns. The [Alembic directory](../apps/api/migrations) contains scaffolding without an initial schema revision. Before changing a populated database, prepare a reviewed migration, test it on a restored copy and verify both data and file paths. See [operations](deployment.md).
