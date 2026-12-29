<div align="center">

<img src="apps/web/src/app/icon.svg" alt="RecallOS logo" width="96" height="96">

# RecallOS

**Read it. Say it back. Remember it tomorrow.**

A multilingual study app for your own PDFs and notes. Read in one language, ask for help in another, and practise recalling what you learned.

[Three-minute demo](docs/demo.md) · [Project guide](docs/Guide.md) · [Architecture](docs/architecture.md) · [Quick start](#quick-start)

<img src="apps/web/public/horizon.webp" alt="" width="100%">

</div>

## One lesson, from reading to recall

Imagine reading about the water cycle in English. You highlight a sentence and ask for an explanation in Marathi. Then you put the book away and try a **Brain Test**.

> The sun warms water in lakes and causes ____ into the air.

In the [sample lesson](docs/demo.md), answering **evaporation** earns 100 in mock mode. RecallOS shows the original sentence and schedules another attempt one day later. Rate your recall at least 60/100 on that review and the next gap grows to six days.

| Feature | What you can do |
|---|---|
| **Library and reader** | Upload a PDF (up to 100 MB and 1,500 pages), paste text or dictate notes. Resume at your saved page, highlight text and ask a question by voice. |
| **Multilingual tutor** | Ask for warm, teacher-style explanations, translations and examples in English or any of 10 Indian languages. Listen to a reply in a dedicated, scrollable explanation panel. |
| **Brain Test** | Type an answer or correct a voice transcript before submitting. Compare feedback with the source passage. |
| **Daily Revision** | Practise what is due, rate your recall and see when each idea will return. |
| **Knowledge Graph** | Compare passages across books before accepting a suggested connection. |
| **Analytics** | Track reading time separately from recall scores and review history. |

Accounts use rate-limited login and registration, bounded inputs, 30-day signed sessions and per-account voice limits. Uploads over 4 MB go directly to object storage (the serverless request-body limit is about 4.5 MB on Vercel), and the library shows the active limits (`/api/v1/upload-limits`).

## Languages

RecallOS supports **11 languages**: English plus the 10 Indian languages Sarvam serves. You choose each purpose separately — the language of a book/PDF, the language of tutor explanations and the language of spoken answers — during onboarding and in **Settings**. Unsupported codes are rejected by the API.

| Code | Language | Code | Language |
|---|---|---|---|
| `en-IN` | English | `ml-IN` | Malayalam (മലയാളം) |
| `bn-IN` | Bengali (বাংলা) | `mr-IN` | Marathi (मराठी) |
| `gu-IN` | Gujarati (ગુજરાતી) | `od-IN` | Odia (ଓଡ଼ିଆ) |
| `hi-IN` | Hindi (हिन्दी) | `pa-IN` | Punjabi (ਪੰਜਾਬੀ) |
| `kn-IN` | Kannada (ಕನ್ನಡ) | `ta-IN` | Tamil (தமிழ்) |
| | | `te-IN` | Telugu (తెలుగు) |

Live translation, explanation and speech use these codes with Sarvam Mayura, Sarvam-105B and Bulbul. In mock mode, Marathi uses a small glossary and every other Indian language returns a labelled mock response; read-aloud falls back to your browser's voices, which vary by device and language. Bundled demo text on the landing page is available in all 11 languages.

## Quick start

For the shortest setup, use Python 3.13, uv and Node.js 22 with npm. This matches the [automated checks](.github/workflows/ci.yml). The API supports Python 3.11 or newer. Open a terminal in the folder containing `run.py`. The first install may need internet access.

```powershell
python run.py
```

The [launcher](run.py) installs dependencies, creates `.env` from [.env.example](.env.example) if missing and starts both servers. It preserves existing settings. A fresh installation runs in **mock mode without an API key**.

1. Wait for **RECALL OS IS READY**. Check [readiness](http://127.0.0.1:8000/api/v1/health/ready) for `"database": "ok"` and `"ai_mode": "mock"` before using the sample. Open [RecallOS](http://localhost:3000) and create an account.
2. Choose Marathi under **Explain passages in**, then **Continue to dashboard**. See [which preferences take effect](docs/frontend.md#language-settings).
3. Go to **Library → Add text** and paste the [sample lesson](docs/demo.md), or upload a PDF with selectable text.
4. Open the book, select a sentence and choose **Explain selection**. Start a **Brain Test** when you’re ready.

Stop both servers with Ctrl+C. For a faster restart, use `python run.py --no-install`. Use `--no-browser` to skip opening a tab.

[Interactive API](http://127.0.0.1:8000/docs) · [Manual setup, Docker and troubleshooting](docs/deployment.md)

## Mock and live AI

Check the [active mode](http://127.0.0.1:8000/api/v1/health/live) before a demo. Both modes save books, answers and review dates.

| Capability | Mock mode | Live mode |
|---|---|---|
| Explanations, questions and feedback | Templates, exercises and keyword checks | Sarvam 105B |
| Translation | Marathi glossary; labelled mock output for other Indian languages | Mayura v1 with source language detection, all 11 languages |
| Spoken answers | Editable placeholder | Saaras v4 transcription |
| Notes and tutor questions | Editable sample draft | [Sarvam Dictate](docs/sarvam-integration.md#dictate-a-note-or-question) |
| Passage search | Local vectors and keyword matches | [EmbeddingGemma 2](docs/models.md#how-search-works) and keyword matches for new books |
| Read aloud | Available browser voices | [Bulbul v4 Pro](docs/sarvam-integration.md#read-aloud-with-bulbul-v4-pro) with the Aparna voice (`aparna_en_edtech`) and lively teacher prosody |
| PDF reading | PyMuPDF extracts selectable text and flags sparse pages | Sarvam Vision reads every page, including scans |

For live mode, follow the [server setup guide](docs/sarvam-integration.md#enable-live-mode). **Live uploads send every PDF page to Sarvam.** New PDF and notes books also send passages for search indexing. Existing books keep their local index until you choose **Upgrade book search** in the reader. Review [privacy and deletion](docs/privacy.md) before using sensitive material.

## How it works

```mermaid
flowchart TD
    Web[Next.js reader] <-->|Books, questions and answers| API[FastAPI server]
    API --> PDF[Validate PDF and split pages]
    PDF -->|Live| Vision[Sarvam Vision]
    Vision --> DB
    PDF -->|Mock| Local[PyMuPDF text extraction]
    API --> Files[(Original PDFs)]
    Local --> DB[(SQLite or PostgreSQL)]
    API <--> DB
    API --> Tutor[Tutor and Brain Test]
    Tutor --> Mock[Local mock responses]
    Tutor -->|Live mode| Sarvam[Sarvam AI]
    Tutor -->|Eligible scores| Review[SM-2 review scheduler]
    Review --> DB
```

The server checks that each initial question’s quotation appears in the book. Follow-ups reuse the original evidence. Python calculates review dates using **spaced repetition**. A follow-up or low-confidence assessment leaves the existing date unchanged.

The reader displays extracted text, so complex PDF layouts can look different. Local installations store the database in `apps/api/recallos.db` and original PDFs in `apps/api/data/books/`. Keep both private and back them up together.

## Explore the project

| Area | Code and documentation |
|---|---|
| Start here | [Project guide](docs/Guide.md) · [Demo walkthrough](docs/demo.md) · [System architecture](docs/architecture.md) |
| Web app | [Next.js, React and TypeScript](apps/web) · [Frontend guide](docs/frontend.md) · [Visual design](docs/design.md) |
| Server | [Python and FastAPI](apps/api) · [Backend guide](docs/backend.md) · [API reference](docs/api.md) |
| Storage | [Database relationships](docs/database.md) · [Privacy and deletion](docs/privacy.md) |
| Learning | [Model implementation](docs/models.md) · [Sarvam integration](docs/sarvam-integration.md) · [Memory and analytics](docs/memory.md) |
| Operations | [Deployment](docs/deployment.md) · [Testing and limitations](docs/testing.md) |

## Development

New to the code? [Trace one answer from the screen to the database](docs/Guide.md#your-first-code-walkthrough). Run these checks after local setup, starting from the repository root.

```powershell
# Backend tests use temporary storage and mock AI
cd apps/api
uv run --locked --extra dev pytest

# Frontend checks
cd ../web
npm run typecheck
npm test
```

See [testing](docs/testing.md) for linting, production builds and manual checks. Mock tests cover application behavior. Live speech, translation and scanned documents require separate checks with representative samples.
