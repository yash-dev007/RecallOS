"""RecallOS API entrypoint. Run: uvicorn app.main:app --port 8000"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import engine, init_db
from app.prompts import MOCK_BANNER
from app.routes import auth, books, learning, tutor

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    init_db()
    yield


app = FastAPI(title="RecallOS API", version="1.0.0", lifespan=lifespan)
_cors_origins = ["http://localhost:3000", "http://127.0.0.1:3000"]
for _origin in [settings.web_url, *settings.cors_origins.split(",")]:
    _origin = _origin.strip().rstrip("/")
    if _origin and _origin not in _cors_origins:
        _cors_origins.append(_origin)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    # Vercel production/preview deployments (auth is a Bearer header, not cookies).
    allow_origin_regex=r"https://[a-z0-9-]+\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

API = "/api/v1"
app.include_router(auth.router, prefix=API)
app.include_router(books.router, prefix=API)
app.include_router(tutor.router, prefix=API)
app.include_router(learning.router, prefix=API)


@app.get("/api/v1/health/live")
def health_live() -> dict:
    return {"status": "live", "ai_mode": settings.ai_provider_mode}


@app.get("/api/v1/health/ready")
def health_ready() -> dict:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    return {
        "status": "ready" if db_ok else "degraded",
        "database": "ok" if db_ok else "unavailable",
        "ai_mode": settings.ai_provider_mode,
        "mock_banner": MOCK_BANNER if settings.is_mock_ai else None,
    }
