[Guide](Guide.md) / Verification

# What has been checked?

| Local check | Observed result |
|---|---|
| Fresh temporary copy, cached dependencies and alternate ports | The launcher served the homepage and the API reported a working database in mock AI mode. |
| Backend | 78 tests passed, including concurrent registration/upload handling, auth rate limits and JWT claim checks, dictation/TTS throttling and caching, upload-limits, tutor bounds and rollback after a failed preferences insert. Two existing deprecation warnings concern the Starlette test client and an HTTP 422 constant. |
| Frontend | 32 tests passed for API requests, error messages, account payloads and password strength, first-time setup, scrolling, language and date formatting. Lint, TypeScript and the production build also passed. |
| [API exercise](api.md#try-one-answer) | The missing word scored 100. Retrying the submission left one review, due in one day. |
| [Demo](demo.md) and [review example](memory.md) | The first question matched page 1, the two books produced a graph suggestion and the review gaps were 1, 6, 16 and 1 days. A low-confidence answer left the schedule alone. |
| Docker Compose | Configuration validated with the PostgreSQL profile. Containers were not started. |

## Live Sarvam smoke test

An isolated FastAPI test used temporary storage, a temporary database and synthetic science samples. The regular server stayed in mock mode.

| Integration | Observed result |
|---|---|
| Mayura | The Marathi translation contained Devanagari text. |
| Bulbul v4 Pro | The server returned a readable six-second WAV file. |
| Saaras v4 and Dictate | Both recognized all four checked keywords from the synthesized clip. Dictate returned a finished draft. |
| Vision and Token Factory | The two-page PDF reached ready status with both topics in page order. EmbeddingGemma handled indexing and the search query. |
| Sarvam 105B | The tutor named the expected process and cited page 1 first. Brain Test generated a question, returned a score in range and recognized a repeated submission. |

These checks confirm connectivity and basic behavior for the sample. They do not measure translation quality, human speech recognition, pronunciation or grading accuracy.

## Passage search comparison

Six synthetic science passages and six matching questions covered English, Hindi and Marathi. Each question had one intended passage. Both methods used the same 70% cosine similarity and 30% keyword coverage, counting ties against the intended passage. No learner data was used.

| Search method | Intended passage ranked first | Mean reciprocal rank |
|---|---:|---:|
| Local token hashing | 2/6 | 0.583 |
| Live EmbeddingGemma 2 | 5/6 | 0.867 |

In order, the topics were evaporation, gravity, photosynthesis, sound, oxygen transport and moonlight. Hosted ranks were 1, 5, 1, 1, 1 and 1. The Hindi question about orbits missed the English gravity passage. This small check does not establish general accuracy or compare the optional E5 model.

## Check the Sarvam integration offline

From `apps/api`, run the [provider tests](../apps/api/tests/test_sarvam.py) and the [PDF retry test](../apps/api/tests/test_r1_flow.py) without a live key.

```powershell
uv run --locked --extra dev pytest tests/test_sarvam.py tests/test_r1_flow.py -k "sarvam or vision or dictation or hosted_search"
```

The tests split 1,001 characters into three Pro requests and verify WAV frame order. They also check long Mayura input, Vision page order, partial results, retries, duplicate jobs, Dictate draft privacy, vector validation, ownership and rollback on indexing failure. The responses are simulated. To assess pronunciation, listen to a permitted sample using an account with Pro access.

## Repeat the automated checks

For a quick first check, open `apps/api` and run the test that takes a reader from registration through a PDF and a Brain Test. It creates its own sample data.

```powershell
uv run --locked --extra dev pytest tests/test_r1_flow.py::test_full_r1_workflow
```

For the full backend checks, stay in `apps/api`.

```powershell
uv sync --locked --extra dev
uv run --no-sync ruff format --check app tests
uv run --no-sync ruff check app tests
uv run --no-sync pytest
```

[Backend fixtures](../apps/api/tests/conftest.py) select temporary SQLite and file storage with mock AI. The [workflow tests](../apps/api/tests/test_r1_flow.py) exercise uploaded PDFs, ownership, answer retries, evidence, graph links, page updates and account behavior. [Auth security tests](../apps/api/tests/test_auth_security.py) cover throttling, normalization, password bounds, token alg/role validation, revocation and no-store headers. [Audit regression tests](../apps/api/tests/test_audit_fixes.py) cover manual-book duplicates, chapter ownership, ask validation, annotation page bounds and upload limits. [Scheduling tests](../apps/api/tests/test_sm2.py) check score thresholds, intervals, lapses and the minimum multiplier. [Session tests](../apps/api/tests/test_session.py) cover the default lifetime.

Stop the web development server before reinstalling packages or building. From `apps/web`, run the frontend checks.

```powershell
npm ci
npm audit --audit-level=moderate
npm run lint
npm run typecheck
npm test
npm run build
```

[Frontend tests](../apps/web/src/lib/api.test.ts) cover validation responses, unexpected error bodies, server error privacy and request headers, alongside account payloads, scrolling, language labels and relative dates. They do not drive a browser. The [CI workflow](../.github/workflows/ci.yml) defines the full sequence for pushes and pull requests.

The engineering sprint added concurrent answer and review tests, rollback checks for page replacement, preference and score validation, configured CORS origins and readiness failures. See the [verification record](engineering-sprint.md) for environment limitations and remaining work.

## Optional first-login browser check

Use the API virtual environment and the production web build from the checks above. Build with the default local API and no browser URL override. Leave ports 8000 and 3416 free. From the repository root, use a separate Python environment with Playwright and Chromium installed.

```powershell
python -m pip install playwright
python -m playwright install chromium
python tests/check_first_login.py
```

The [browser check](../tests/check_first_login.py) starts Next.js and FastAPI on loopback with temporary SQLite storage and mock AI. It creates two disposable accounts and exercises signup errors, login, logout, the tour at phone and desktop widths, saved book language and interrupted deletion requests. It checks the local build independently of the [hosted API configuration](deployment.md#vercel-web-app).

## Manual release checklist

| Try this with disposable data | Expected observation |
|---|---|
| Follow the [demo](demo.md) and reload after submitting | Submitted answers remain and an unfinished test can resume |
| Upload the same PDF twice under one account | The second upload reports a conflict |
| Open a book with a second account | The other reader cannot retrieve it |
| Deny microphone permission | A typed answer remains possible |
| In a fresh mock test, answer the first sample question with “unsure” | The answer is saved and the review date stays unchanged |
| Open a due review, rate it and reload | The new date and history entry persist |
| Use a keyboard and a narrow screen with text in several supported languages (for example Marathi, Tamil and Bengali) | Controls remain reachable and characters remain legible |
| Set the book, explanation and answer languages to different Indian languages, then reload | Preferences persist, pickers show native-script labels and the reader replies in the chosen explanation language |
| Delete a disposable book | Verify removal of associated records and the original file |

## Checks requiring separate evidence

Use [diagnostics](sarvam-integration.md) first. Compare a live transcript with an actual recording and have a fluent reader check the explanation and playback. Compare OCR with a known scanned page. Exercise provider outages, simultaneous submissions, worker coordination and PostgreSQL backup restoration before relying on those paths. Record the mode, sample, expected result and actual result without including private content.
