# RecallOS · A reader’s guide

**Can I explain yesterday’s reading without looking at the page?** RecallOS helps a reader try, see what they missed and decide when to try again.

Imagine Mira reading about the water cycle in English. She wants help in Marathi. She selects a sentence, asks for an explanation and then closes the passage to test herself. When she submits her answer, she can compare the feedback with the original sentence. Tomorrow she can return to that one idea without searching the whole book.

```mermaid
flowchart LR
    A[Read a passage] --> B[Ask for help]
    B --> C[Answer from memory]
    C --> D[Compare with the source]
    D --> E[Review when due]
    E --> C
```

### If you have three minutes

1. [Try Mira’s example](demo.md). It includes the text, an answer and what to look for on screen.
2. [See how the parts fit together](architecture.md). Follow a book from upload to review.
3. [Check what the score means](memory.md). See why two correct answers can lead to different review dates.

**What the demo proves.** In mock mode, the app really saves books, checks source passages and calculates dates. It simulates the language and speech services. A successful demo shows how the workflow fits together. It cannot establish translation accuracy or a lasting improvement in memory.

### Your first code walkthrough

Start the [app](../README.md#quick-start) and try the [sample lesson](demo.md). Follow **Submit answer** through these files. You can do this with mock AI.

| Step | Where to look | What to notice |
|---|---|---|
| 1. Send | [Brain Test page](../apps/web/src/app/learn/page.tsx) → [API client](../apps/web/src/lib/api.ts) | The page sends the edited answer and a retry key. The client adds the sign-in token. |
| 2. Check | [AnswerSubmit](../apps/api/app/schemas.py) → [submit_answer](../apps/api/app/routes/learning.py) | The server validates the request, checks ownership and looks for a previous submission. |
| 3. Grade | [Learning engine](../apps/api/app/services/learning/engine.py) → [Sarvam client](../apps/api/app/services/sarvam/client.py) | Local rules or a live model return a score and confidence. |
| 4. Schedule | [Review calculation](../apps/api/app/services/memory/sm2.py) → [database records](../apps/api/app/models.py) | An eligible answer changes the schedule and adds a history row. |
| 5. Confirm | [Daily Revision](../apps/web/src/app/revision/page.tsx) | The new question appears under **Coming up**. |

To follow the same path without clicking through the site, try the [API exercise](api.md#try-one-answer) or run the [focused test](testing.md#repeat-the-automated-checks).

### Explore by question

| I want to know… | Open |
|---|---|
| How do I start the app? | [Project README](../README.md) |
| What does each screen do? | [Frontend](frontend.md) · [Visual design](design.md) |
| What happens after a click? | [Backend](backend.md) · [API reference](api.md) |
| Where are my files, notes and answers? | [Database and relationships](database.md) |
| How does the app choose a passage and judge an answer? | [Model implementation](models.md) |
| Which requests go to Sarvam? | [Language and voice integration](sarvam-integration.md) |
| How do reviews, progress and connections work? | [Memory and analytics](memory.md) |
| What leaves my device and what can I delete? | [Privacy and access](privacy.md) |
| What has been checked? | [Testing and limitations](testing.md) |
| How do I run and maintain it? | [Setup and deployment](deployment.md) |

### Four terms used throughout

- **Passage** means a short piece of the book. A **chunk** is the piece the system stores for searching.
- **Evidence** is a quotation that lets you check a question against the book.
- **Concept** is an idea to revisit. A new Brain Test usually represents it with one question, even if several words matter in the answer.
- **Schedule** means the current review date for that idea. **History** records earlier decisions.
