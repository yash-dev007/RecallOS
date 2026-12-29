[Guide](Guide.md) / Setup and operations

# Run and maintain RecallOS

Choose one way to start RecallOS. Use [the launcher](../README.md#quick-start) for a demo, two terminals to debug individual services, or [Docker](#docker-and-background-work) for a separate PostgreSQL environment. They use the same default ports, so stop one setup before starting another.

## Local setup

Install Python 3.11 or newer, uv, Node.js and npm. The CI workflow uses Python 3.13 and Node 22. Start both terminals in the project root, the directory containing `run.py`. Check that `python --version`, `uv --version`, `node --version` and `npm --version` all work.

The API defaults to SQLite and mock mode. For custom settings, copy [.env.example](../.env.example) to `.env` in the root only if no file exists. Use plain `KEY=value` lines without surrounding quotes. The API checks the root file first, then its working directory only if the root file is missing. Settings already exported in the process take priority.

**Terminal 1 · API**

```powershell
cd apps/api
uv sync --locked --extra dev
uv run --no-sync uvicorn app.main:app --port 8000 --reload
```

**Terminal 2 · website**

```powershell
cd apps/web
npm ci
npm run dev
```

Open [the website](http://localhost:3000). Check [readiness](http://127.0.0.1:8000/api/v1/health/ready) for `status` equal to `ready` and `database` equal to `ok`. Database outages return HTTP 503 so readiness probes and the launcher can detect them. Liveness remains available during an outage. This check does not contact Sarvam. Stop each server with Ctrl+C.

Development writes its assets to `.next-dev`. Production builds and `npm run start` use `.next`. If a tab was open during the change, reload it to fetch the new development assets.

## Settings that change behavior

| Variable | Effect |
|---|---|
| `DATABASE_URL` | Defaults to `sqlite:///./recallos.db`. For PostgreSQL (e.g. Neon) use its connection string; a `postgres://` URL is auto-upgraded to the `postgresql+psycopg://` driver, which is a core dependency. |
| `STORAGE_DIR` | PDF directory, default `./data/books` relative to the server’s working directory (`/tmp/recallos-books` on Vercel, where only `/tmp` is writable and is ephemeral) |
| `MAX_UPLOAD_MB`, `MAX_PDF_PAGES` | Defaults of 100 and 1,500. Exposed publicly by `GET /api/v1/upload-limits` and shown in the Library upload section. Files over 4 MB use presigned direct uploads because serverless hosts (Vercel) reject request bodies over ~4.5 MB. |
| `AI_PROVIDER_MODE`, `SARVAM_*` | [Local simulations or live calls](sarvam-integration.md) |
| `JWT_SECRET`, `JWT_TTL_MINUTES` | Server signing key and session lifetime, default 43,200 minutes |
| `TRUSTED_PROXY_HOPS` | Number of reverse proxies in front of the API that append to `X-Forwarded-For` (default 1; auth throttling reads the rightmost entries only). Set 0 if clients can reach the API directly so the header is ignored entirely. |
| `WEB_URL` | Exact browser origin allowed by CORS, default `http://localhost:3000`. Use the deployed web origin in production. Development also permits localhost and 127.0.0.1 on port 3000. |
| `API_URL` | FastAPI origin reachable from Next.js, default `http://127.0.0.1:8000`. Next forwards same-origin `/api/v1/*` requests there. The launcher supplies its selected backend port and Compose builds with `http://api:8000`. On Vercel this variable is injected by the `web`→`api` service binding — do not set it manually. |
| `NEXT_PUBLIC_API_URL` | Leave empty for same-origin access, including phones. For a separate public API, supply its HTTPS origin and allow the site via `WEB_URL`. Loopback addresses in this browser override point to the visitor's own device. |
| `SUPABASE_JWT_SECRET` | Optional additional shared signing secret for HTTP tokens. A valid external identity can create a local profile. PDF storage still uses the filesystem. |

Set web variables in the Next.js process before development or build. Editing the root `.env` alone does not configure Next.js. Rebuild after changing either URL. A hosted web server needs a reachable FastAPI service. Check `/api/v1/health/ready` on the website before registration.

Restart after changing server settings. To use an existing PostgreSQL server, set `DATABASE_URL` and add `--extra postgres` to the **Terminal 1** sync command. For [optional local embeddings](models.md), add `--extra embeddings` to the same command. Keep the `--no-sync` launch command shown above so uv preserves the installed extras. The root launcher installs only the development extra.

## Vercel web app

Deploy from the **repository root** as one multi-service project (see [Vercel — one multi-service project](#vercel--one-multi-service-project-free-tier) below): the root `vercel.json` runs `apps/web` and `apps/api` as separate services behind one domain, with a binding injecting the API's internal URL into `web` as `API_URL`. Do not use `apps/web` as the project root and do not set `API_URL` manually on Vercel. Leave `NEXT_PUBLIC_API_URL` empty so the browser uses same-origin `/api/v1/*`. A frontend deployment alone cannot create accounts — the `api` service and its Postgres database must be deployed with it.

## Docker and background work

The [Compose file](../compose.yaml) requires a root `.env`. If you skipped local setup, create this file from [.env.example](../.env.example) first. The database is behind the `postgres` profile. With Docker running, use these commands from the root.

```powershell
docker compose --profile postgres config --quiet
docker compose --profile postgres up -d db
docker compose --profile postgres exec db pg_isready -U recallos
```

Repeat the last check until PostgreSQL reports that it accepts connections. Then start the two application services.

```powershell
docker compose --profile postgres up --build api web
```

Open [the website](http://localhost:3000) and check [API readiness](http://localhost:8000/api/v1/health/ready).

- **Data.** Compose overrides the API database URL. Local SQLite accounts and books stay separate. The `pgdata` volume holds PostgreSQL data and `apidata` holds files under `/data`. Keep `STORAGE_DIR` inside that mount.
- **Shutdown.** Press Ctrl+C, then run `docker compose --profile postgres down` to stop the database and remove the containers while retaining the named volumes.
- **Hosting.** These credentials and published ports are for development.

The API already schedules PDF processing. The optional worker (`uv run --no-sync python -m app.workers.run_worker` from `apps/api`) polls queued jobs. Both paths claim a queued job with the same conditional database update. Use the same database, file location and AI settings for both. A process crash can leave a job running and requires operator review before resubmission.

## Vercel — one multi-service project (free tier)

The root [`vercel.json`](../vercel.json) deploys this repo as a single Vercel project with two services: `web` (`apps/web`, Next.js) is public on all paths, and `api` (`apps/api`, FastAPI — auto-detects the `app` object in `app/main.py`, no Dockerfile) is reachable publicly only under `/api/*`. A service binding injects the api service's internal URL into `web` as `API_URL` (don't set that variable manually — the binding owns it); locally `vercel dev` runs both services together.

SQLite will not survive serverless cold starts and `/tmp` is the only writable path (PDFs default there on Vercel and are ephemeral — extracted text lives in the database), so the API needs an external Postgres. This repo is already linked to Neon (`neon init` populated the root `.env` with `DATABASE_URL` etc., and the schema tables exist there). On the **single Vercel project** set:

| Variable | Value |
|---|---|
| `DATABASE_URL` | The Neon pooled connection string (`postgres://` is auto-upgraded to the psycopg driver) |
| `JWT_SECRET` | A long random string (not the dev default) |
| `WEB_URL` | `https://<project>.vercel.app` |
| `AI_PROVIDER_MODE` | `live` with `SARVAM_API_KEY` for real AI, or `mock` for a free demo (leave `APP_ENV` unset/`development` for mock — production refuses it) |
| `SARVAM_TTS_DEFAULT_SPEAKER` | Read-aloud voice for live Bulbul TTS, e.g. `aparna_en_edtech`. Optional: when unset the API falls back to `aparna_en_edtech` for `bulbul:v4-pro`; only used in live mode |

Leave `NEXT_PUBLIC_API_URL` empty/unset so the browser calls same-origin `/api/v1/*`, which the top-level rewrite routes to the `api` service. Verify `https://<project>.vercel.app/api/v1/health/live` before testing registration. Free-tier limits to expect: request bodies up to 4.5 MB (the app sends PDFs over 4 MB straight to object storage via presigned URLs, and shows the active limit from `/api/v1/upload-limits`), function timeouts for PDF processing so keep uploads small in the demo, and no long-running worker - the API's `BackgroundTasks` path handles processing. Auth rate limits are in-process per warm instance; for strict multi-instance quotas use a shared store. Production requires `JWT_SECRET` of at least 32 characters and `WEB_URL` set to the exact site origin.

The same `apps/api` `Dockerfile` still deploys unchanged to Render/Railway/Fly with persistent `DATABASE_URL`/`STORAGE_DIR` when you outgrow the free tier.

## Before a public release

1. Set `APP_ENV=production`, a private `JWT_SECRET` and verified live settings. The application refuses mock mode and the development signing secret in production.
2. Set `WEB_URL` to the deployed browser origin (scheme, host and optional port, without a path). Production allows only that origin (plus `*.vercel.app` preview deployments on Vercel); development additionally allows local port 3000. Use HTTPS for the site and API, including microphone access outside localhost.
3. Use persistent storage and private database credentials. Review [access and deletion](privacy.md), remove walkthrough accounts and test owner isolation.
4. Back up the database and PDF directory at the same point in time. Test restoration in an isolated environment. Plan [schema changes](database.md) before upgrading.
5. Run [release checks](testing.md) against a staging copy. Verify registration, upload, read, test and review. For rollback, pause writes, restore compatible application versions and verify the data schema. If restoring a snapshot is necessary, account for newer writes before replacing any records.

## Troubleshooting

| Symptom | First check |
|---|---|
| Port already in use | Check whether RecallOS is already running. For a busy API port, try `python run.py --backend-port 8001` and use 8001 for API links. For a different frontend port, set `WEB_URL` to its browser origin before starting the API. |
| Browser cannot load books | Check API readiness, browser API origin, allowed origins and sign-in. |
| Upload succeeds but book fails | Read the book status error. Check encryption, page limits and access to the source file. In live mode check Vision access before retrying the entire PDF. |
| Read aloud returns 502 | Confirm [Bulbul v4 Pro access](sarvam-integration.md#read-aloud-with-bulbul-v4-pro), check the model and speaker overrides, then restart the API after changes. |
| Ready book produces no questions | Inspect extracted text. Try the [sample notes](demo.md) or a selectable PDF. |
| Recording gives a placeholder | Check `ai_mode`. In mock mode type your answer. |
| No review due immediately | Check **Coming up** and evaluation confidence. The first eligible answer creates a one-day interval. |
| Review update conflicts | Reload the current schedule before rating again. |
