[Guide](Guide.md) / Privacy

# What happens to my information?

Uploading a document sends it to the RecallOS server. With the default local setup, that server runs on your computer. A hosted installation stores it on the operator’s system. Use sample material for a public demonstration.

| Action | What RecallOS keeps | What a live request may send to Sarvam |
|---|---|---|
| Upload a PDF | Original file, extracted pages, search data and processing records | All pages and the selected PDF language, including on retry |
| Ask for help | Conversation, question or context excerpt, reply and references | Selection or relevant passages, question and instructions |
| Listen | Usage information | Text to be spoken and voice settings |
| Dictate a note or question | Usage metadata. The draft stays in the form until inserted and saved or sent. Upload handling can use temporary storage. | Recording and instructions for formatting a note or question |
| Record a Brain Test answer | Transcript in a voice session. Upload handling can use temporary storage. | Recording for transcription |
| Index a new book or upgrade search | Search vectors linked to passages | Text from PDF pages or notes books for embedding, and search questions at query time |
| Submit an answer | Answer text, supplied transcript, feedback and possible review changes | Answer, question, expected ideas and source excerpt |
| Rate a review | Score, updated date and history | The scheduler runs locally on the server |

**Brain Test saves the original transcript before you edit it.** The [transcription route](../apps/api/app/routes/tutor.py) saves it even if you leave without submitting. Editing it changes the answer sent for grading. Dictate drafts do not create voice sessions. Sarvam lists an [eight-day retention window for Document AI](https://docs.sarvam.ai/doc-ai/api/document-intelligence/languages-formats-limits). Deleting a local book does not delete provider copies. Browser speech also depends on the device and browser. Mock mode makes no Sarvam calls.

## Who can see my work?

The app stores a salted password hash for local accounts. On sign-in, the server issues a signed token. The browser keeps it in local storage. The default lifetime is 30 days (`JWT_TTL_MINUTES=43200`). Keep it private. The API checks the token and resource ownership. For example, a request for another reader’s book returns 404.

A successful logout revokes the current token and clears local access across tabs. Other signed-in sessions remain active. If the API is unreachable, local sign-out alone cannot revoke the server token.

## What deletion changes

- **Annotation** removes the selected note, highlight or bookmark.
- **Book** removes related reading and test records, its tutor conversations and concepts with no other book source. Linked schedules and history disappear with deleted concepts. Voice sessions and usage records are stored at account level.
- **Account** removes the local profile and associated books, preferences, concepts, conversations, voice sessions and usage records. An external identity provider has its own account lifecycle.

File removal happens after the database commit, only for paths directly inside the configured storage folder. A storage failure can leave a file behind. These actions cannot establish deletion from independent backups or third-party systems.

## Before hosting

Protect the database, PDFs, backups and environment file. Keep tokens out of logs, including WebSocket query strings. Remove public walkthrough accounts. Review retention, browser script access to local storage and provider permissions before accepting sensitive material.

[Authentication code](../apps/api/app/core/security.py) · [Account deletion](../apps/api/app/routes/auth.py) · [Book deletion](../apps/api/app/routes/books.py) · [Deployment](deployment.md)
