# Engineering sprint verification

The sprint started from `6698ba0718445f5c3240fa6548af7d88aa4c3ad7` on `main` with a clean checkout. Work is isolated on `fix/engineering-stability-sprint` for review through the repository's existing pull request workflow.

## Changes

| Milestone | Scope | Regression evidence |
|---|---|---|
| `624986d` — answer retries | Learning API and backend guide | Retries with missing or different keys save one answer and one review, including simultaneous submissions. |
| `486f22b` — study input validation | Request schemas | Six new tests reproduced invalid persisted preferences and unchecked review scores before the fix. |
| `5afd712` — web API client | Shared fetch client | Seven failing cases reproduced unreadable validation errors, exposed server details and lost request headers. All 20 frontend tests now pass. |
| `6288570` — manual page integrity | Library API | Replacement removes stale chunks, preserves chapters, updates counts and ordering, and keeps the old page when indexing fails. |
| `3ad132d` — deployment behavior | Settings, middleware, readiness and operations guide | Configured origins pass preflight, unknown origins fail, and database outages return 503 without connection details. |
| `6d44be5` — dependency security | Web manifest, lockfile and CI | PostCSS 8.5.35 throughout; Vitest 5.1.2 with Vite 8.4.6. Clean installation and complete npm audit pass. Next.js remains on 15.5.31. |
| Final concurrency hardening | Learning API, concurrency tests and guides | First review creation serializes; stale versions return 409. Grading allows unrelated writes, while concurrent retries preserve one answer, follow-up, evaluation event and review. |

## Verification

Baseline: 34 backend tests and 12 frontend tests passed. Backend formatting/lint, frontend lint/types and production build passed before source changes. Production npm audit initially reported two advisories; the broader audit found eight affected dependency entries, including test tooling.

Final verification uses Python 3.12.10, Node 24.19.0 and npm 11.17.0 on Windows. CI uses Python 3.13 and Node 22; it has not been observed running for this branch locally.

| Check | Result |
|---|---|
| Backend locked dependency installation | PASS — `uv sync --locked --extra dev` |
| Backend formatting and lint | PASS — Ruff over `app` and `tests` |
| Backend tests | PASS — 56 tests with isolated SQLite/storage and mock AI |
| Backend bytecode compilation | PASS — `python -m compileall -q app` |
| Frontend locked dependency installation | PASS — `npm ci` |
| Frontend lint and types | PASS — `npm run lint`, `npm run typecheck` |
| Frontend tests | PASS — 20 tests |
| Frontend production build | PASS — all 15 pages generated |
| Dependency security | PASS — npm audit and pip-audit of installed backend packages report no known vulnerabilities |
| Credential pattern scan | PASS — no matching private keys or GitHub/AWS token patterns in tracked source; this is a limited scan, not proof that no secret exists |
| Local HTTP smoke | PASS — production website, readiness, registration, notes, Brain Test, answer retry, dashboard and logout, using a disposable database |
| Live Sarvam / Supabase | BLOCKED — no configured live credentials; provider contracts use simulated responses |
| Docker / PostgreSQL integration | BLOCKED — Docker CLI is installed, but the engine is unavailable and no PostgreSQL instance is configured |

The two pre-existing warnings are Starlette's httpx test-client deprecation and an HTTP 422 constant deprecation. No configured Python static type checker exists. The frontend tests and HTTP smoke do not replace browser interaction, responsive layout, microphone permission or accessibility checks.

## Remaining work

- Verify these changes against PostgreSQL and real Sarvam/Supabase accounts in staging. Production requires a private `JWT_SECRET`, `AI_PROVIDER_MODE=live`, `SARVAM_API_KEY`, the deployed `WEB_URL`, and appropriate `DATABASE_URL`/persistent `STORAGE_DIR`. Build the web application for same-origin API access (leave `NEXT_PUBLIC_API_URL` empty; on Vercel the root `vercel.json` routes `/api/*` to the `api` service).
- Concurrent requests can redundantly call AI before one wins the answer transaction. They cannot persist duplicate answers through this route. A durable task/claim mechanism would be needed to avoid redundant provider billing without holding database locks across network requests.
- Alembic has scaffolding but no initial schema revision. Startup creates missing tables and does not migrate existing columns. Docker currently installs unpinned backend packages; its reproducibility should be addressed separately.
- Account request schemas still need stronger email/length validation and registration-conflict handling. Rate limiting and a deployment-level abuse policy remain work for a public release.
- Saved book language, answer language and Bulbul speaker preferences still do not control every frontend request; see the existing frontend guide. Browser journey and real microphone/speech testing remain manual release checks.
- Page replacement removes stale search passages. Existing study records keep their saved evidence, and source links to removed chunks become null through the existing foreign key rule. Reconciliation of older study material after edits needs a separate product decision.
- No production data, deployment settings or credentials were modified. Dependency caches, virtual environments, build output and disposable smoke scripts remain ignored local files.
