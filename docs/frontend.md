[Guide](Guide.md) / Frontend

# What the reader sees

The frontend is the part that runs in a browser. It shows the page, collects a selection or an answer and displays the server’s response. Next.js gives each screen a URL. React updates the parts that change.

```mermaid
flowchart TD
    A[Sample lesson] --> B[Register or sign in]
    B --> C[First visit preferences]
    C --> D[Overview]
    B -->|Returning reader| D
    D --> L[Library]
    L --> R[Reader and tutor]
    R --> T[Brain Test]
    L --> T
    T --> V[Daily Revision]
    D --> V
    D --> H[Analytics and Knowledge Graph]
```

## Screen guide

| Address | What to try |
|---|---|
| `/` | Try the illustrated sample lesson before registering. It is separate from saved study records. |
| `/register`, `/login` | Create an account or sign in using the shared account form (lighthouse split layout, inline validation, password strength meter, show/hide password, Caps Lock hint and a matching skeleton while the session is checked). |
| `/onboarding` | Choose separate languages for the book, explanations and spoken answers, plus a curated Aparna reading voice and daily goal. |
| `/dashboard` | Resume reading, check today’s goal and see what needs attention. A workspace skeleton shows while the session loads. |
| `/library` | Search titles or authors, upload a PDF (limits shown in the header: 100 MB / 1,500 pages, files over 4 MB go directly to storage), type or dictate at least 40 characters, or delete a book. |
| `/reader/[bookId]` | Move by page or chapter, select text, consult the tutor, listen, bookmark, highlight or save notes. The ID identifies the open book. |
| `/learn` | Start a Brain Test, submit an answer, inspect feedback or resume from Recent tests. |
| `/revision` | Separate due items from future reviews. Recall the answer before checking it and rating yourself. |
| `/knowledge` | Inspect suggested connections and their evidence. Look for **Proposed connections** and the **Saved** label. Nearby passages may appear when there is no match. |
| `/analytics` | Compare reading activity, score distribution and recent reviews. |
| `/settings` | Adjust preferences, time zone and goals, or manage the account. |

## First visit

Saving language setup for the first time sets the existing profile flag `onboarded`. The web app then offers a five-step tour on the dashboard. The invitation is held once per account in the session query cache. Finishing, skipping, closing or refreshing leaves setup complete. Use **Settings → Restart tour** to return to the guide. Existing accounts with completed setup can use the same control.

## Language settings

The reader uses the saved explanation language unless you change it on the page. The library uses your saved book language for new material.

| Setting | Current behavior |
|---|---|
| Book language | **PDF language** starts with your saved choice. You can override it for uploads without changing the language of pasted notes or your profile. Mayura detects the source language when translating. |
| Answer language | Brain Test uploads a recording without a language parameter. Live transcription relies on automatic detection. |
| Bulbul speaker | The web player sends text and language only. The server selects the [Bulbul v4 Pro voice](sarvam-integration.md#read-aloud-with-bulbul-v4-pro) from the saved `tts_speaker` preference, falling back to `aparna_en_edtech` (Aparna). Settings and onboarding offer the same curated Aparna personas and preserve custom values. |

The reader requests speech in the reply language. Brain Test requests English playback for question prompts. Listen/Replay buttons show a spinner while audio is generated, prevent duplicate requests, and switch to Stop during playback. In the reader, [dictation](sarvam-integration.md#dictate-a-note-or-question) shows a spinner and recording waveform, presents an editable draft, and appends to the current note or opens **Ask** with the new question. Saving and sending remain separate actions.

## Explanation panel

Tutor output is not squeezed into the narrow tutor sidebar. It opens in a dedicated card below the page text with its own header (mode + language), Listen/Stop control, close button, generated status message, scrollable body (72ch width, custom scrollbar) and footer with sources/model. A matching skeleton appears while the tutor is thinking, and the card scrolls into view when a new explanation arrives. Reader pages show an error banner instead of “No text on this page” if the page request fails.

## What survives a refresh?

- **Saved on the server** — reading progress, annotations, submitted answers, unfinished tests and review dates.
- **Saved in the browser** — the sign-in token shared by tabs in that browser profile.
- **Temporary** — text you have typed but have yet to submit. A successful transcription may already have a server record before you edit it.

The reader shows extracted text. This lets readers select words directly, but a printed table, illustration or multi-column layout may look different.

## How a click reaches the server

Select at least 12 characters so the reader captures the selection. For **Explain selection**, the reader sends the selected words, book ID, page and language through the [API client](../apps/web/src/lib/api.ts). The client adds the sign-in token. The response includes the explanation and any matched references. Choosing **Listen** makes a separate request.

| Code | Responsibility |
|---|---|
| [Pages](../apps/web/src/app) | Screen layout, local input and actions |
| [Shell](../apps/web/src/components/Shell.tsx) and [session hook](../apps/web/src/hooks/useSession.ts) | Signed-in navigation and session state |
| [Providers](../apps/web/src/components/Providers.tsx) | TanStack Query shares server data. Pages refresh affected queries after changes such as adding a note. |
| [Reading timer](../apps/web/src/hooks/useReadingSession.ts) | Tracks active reading and pauses after 90 seconds of inactivity |
| [Recorder](../apps/web/src/hooks/useRecorder.ts) | Requests microphone access, measures input and stops at about 29 seconds. Typing remains available. |
| [Shared controls](../apps/web/src/components/ui.tsx) | Reusable controls and feedback, including the mock-mode notice |

[Design and accessibility](design.md) · [Server behavior](backend.md) · [Interpreting charts](memory.md)
