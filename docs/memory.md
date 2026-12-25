[Guide](Guide.md) / Memory and analytics

# Why does the same question come back?

Mira remembers “evaporation” today. RecallOS asks again tomorrow. If she remembers it then, the next gap grows to six days. This is **spaced repetition**. Each idea has its own calendar.

```mermaid
flowchart TD
    A[Brain Test answer] --> B{Follow-up or low confidence?}
    B -->|Yes| C[Save answer and keep calendar unchanged]
    B -->|No| D[Use score]
    E[Daily Revision self-rating] --> D
    D --> F{At least 60?}
    F -->|No| G[Reset streak and revisit in one day]
    F -->|Yes| H[Advance successful review count]
    G --> I[Save date and history]
    H --> I
```

## A worked example

Assume each review happens when due. Every gap starts at the time of the latest rating.

| Day | Score | What happens | Next due |
|---|---:|---|---|
| 0 | 100 | First success, wait one day | Day 1 |
| 1 | 80 | Second success, wait six days | Day 7 |
| 7 | 80 | Third success, round 6 × 2.6 to 16 days | Day 23 |
| 23 | 45 | Record a lapse and reset consecutive successes | Day 24 |

A low **score** indicates difficulty. Low **confidence** means the evaluator is unsure it can judge. Only the first of these, with adequate confidence, should shorten a test-based interval.

### The calculation

[SM-2 in Python](../apps/api/app/services/memory/sm2.py) converts scores to ratings. Each threshold includes its lower bound.

| Minimum score | 0 | 20 | 40 | 60 | 75 | 90 |
|---|---:|---:|---:|---:|---:|---:|
| Rating | 0 | 1 | 2 | 3 | 4 | 5 |

The interval multiplier starts at 2.5. Ratings from 0 through 5 change it by −0.80, −0.54, −0.32, −0.14, 0 and +0.10 respectively. It stays at or above 1.3. After two successes, the next successful interval uses the previous gap times the updated multiplier, rounded to days.

## What appears today?

The [learning routes](../apps/api/app/routes/learning.py) compare the next timestamp with the current time in UTC. Due items with a previous rating below 3 come first, then other due items. The challenge shows up to five distinct cards. **Coming up** shows up to ten future cards. **Save review & reschedule** sends your self-rating and the current schedule version. The practice text stays on the page. Only the rating changes the calendar and adds a history entry.

## What the numbers tell you

| Display | Interpretation |
|---|---|
| Overview recent average | Up to the latest 50 submitted answers. The answer count covers the full history. |
| Analytics average and score bands | All submitted answers, including follow-ups. The retention endpoint also returns the 20 latest review records. |
| Reading time | Focused minutes grouped by the session start date in the reader’s time zone. The chart shows up to seven dates with sessions. Older records may include estimates from page turns. |
| Pages in Analytics | Counts recorded page changes. Revisiting a page can increase the count. |
| Reading progress | Saved page divided by page count. Reaching the last page says nothing about recall. |
| Weak concepts | Review items with recorded lapses and available source context. A lapse can remain in history after improvement. |

A missing average means there are no answers yet. A zero means answers received a score of zero. Simulated accounts can include mock results.

## How two books become connected

The Knowledge Graph looks for shared phrases or distinctive terms in source excerpts. Before any test, the library search looks for repeated two-word names such as “Mira Patel” in distinct excerpts from different books. After tests, it can also compare the evidence on study cards. Inspect the two passages before accepting. Shared words can have different meanings. The server rechecks evidence before accepting a connection, and a library match alone creates no review.

[Database relationships](database.md) · [Evaluation](models.md)
