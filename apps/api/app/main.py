"""RecallOS API entrypoint. Run: uvicorn app.main:app --port 8000"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response, status
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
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
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    # Vercel preview deployments (auth is a Bearer header, not cookies).
    allow_origin_regex=r"https://[a-z0-9-]+\.vercel\.app",
    # Bearer auth does not rely on ambient cookies, so never allow credentialed CORS.
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    path = request.url.path
    if path.startswith((f"{API}/auth/", f"{API}/me/")) or path == f"{API}/me":
        response.headers.setdefault("Cache-Control", "no-store")
    return response


API = "/api/v1"
app.include_router(auth.router, prefix=API)
app.include_router(books.router, prefix=API)
app.include_router(tutor.router, prefix=API)
app.include_router(learning.router, prefix=API)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> Response:
    if request.url.path.startswith(f"{API}/auth/"):
        # The default "input" can contain a password or even the whole body.
        issues = [{key: issue[key] for key in ("type", "loc", "msg")} for issue in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": issues})
    return await request_validation_exception_handler(request, exc)


@app.get("/api/v1/health/live")
def health_live() -> dict:
    return {"status": "live", "ai_mode": settings.ai_provider_mode}


@app.get("/api/v1/health/ready")
def health_ready(response: Response) -> dict:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "status": "ready" if db_ok else "degraded",
        "database": "ok" if db_ok else "unavailable",
        "ai_mode": settings.ai_provider_mode,
        "mock_banner": MOCK_BANNER if settings.is_mock_ai else None,
    }
