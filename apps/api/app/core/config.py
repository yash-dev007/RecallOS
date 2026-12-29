"""Environment configuration. Secrets stay server-side only."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit


def _load_dotenv() -> None:
    for candidate in (Path(__file__).resolve().parents[4] / ".env", Path.cwd() / ".env"):
        if candidate.is_file():
            for line in candidate.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, _, value = line.partition("=")
                    value = value.strip()
                    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                        value = value[1:-1]
                    os.environ.setdefault(key.strip(), value)
            break


_load_dotenv()


def _clean_env(value: str) -> str:
    # Values pasted from a .env file (e.g. into a hosting dashboard) often keep
    # their surrounding quotes; strip them so process-env reads behave like files.
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _normalize_database_url(url: str) -> str:
    # Hosts like Neon/Supabase hand out postgres:// URLs; SQLAlchemy needs the driver.
    url = _clean_env(url) or "sqlite:///./recallos.db"
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


@dataclass(frozen=True)
class Settings:
    app_env: str = field(default_factory=lambda: _clean_env(os.getenv("APP_ENV", "development")))
    web_url: str = field(
        default_factory=lambda: _clean_env(os.getenv("WEB_URL", "http://localhost:3000")).rstrip(
            "/"
        )
    )
    database_url: str = field(
        default_factory=lambda: _normalize_database_url(
            os.getenv("DATABASE_URL", "sqlite:///./recallos.db")
        )
    )
    jwt_secret: str = field(
        default_factory=lambda: os.getenv("JWT_SECRET", "dev-only-change-me-in-production")
    )
    jwt_ttl_minutes: int = field(default_factory=lambda: int(os.getenv("JWT_TTL_MINUTES", "43200")))
    # Number of reverse proxies that append to X-Forwarded-For in front of the
    # API. 0 ignores the header entirely (directly exposed API).
    trusted_proxy_hops: int = field(
        default_factory=lambda: int(_clean_env(os.getenv("TRUSTED_PROXY_HOPS", "1")) or "1")
    )
    ai_provider_mode: str = field(
        default_factory=lambda: _clean_env(os.getenv("AI_PROVIDER_MODE", "mock")).lower()
    )
    sarvam_api_key: str = field(default_factory=lambda: os.getenv("SARVAM_API_KEY", ""))
    sarvam_base_url: str = field(
        default_factory=lambda: os.getenv("SARVAM_BASE_URL", "https://api.sarvam.ai").rstrip("/")
    )
    sarvam_llm_model: str = field(
        default_factory=lambda: os.getenv("SARVAM_LLM_MODEL", "sarvam-105b")
    )
    sarvam_stt_model: str = field(
        default_factory=lambda: os.getenv("SARVAM_STT_MODEL", "saaras:v4")
    )
    sarvam_tts_model: str = field(
        default_factory=lambda: os.getenv("SARVAM_TTS_MODEL", "bulbul:v4-pro")
    )
    sarvam_translation_model: str = field(
        default_factory=lambda: os.getenv("SARVAM_TRANSLATION_MODEL", "mayura:v1")
    )
    sarvam_tts_speaker: str = field(
        default_factory=lambda: os.getenv("SARVAM_TTS_DEFAULT_SPEAKER", "")
    )
    supabase_url: str = field(default_factory=lambda: os.getenv("SUPABASE_URL", ""))
    supabase_jwt_secret: str = field(default_factory=lambda: os.getenv("SUPABASE_JWT_SECRET", ""))
    # SMTP for transactional mail (email verification). Disabled unless set.
    smtp_host: str = field(default_factory=lambda: _clean_env(os.getenv("SMTP_HOST", "")))
    smtp_port: int = field(
        default_factory=lambda: int(_clean_env(os.getenv("SMTP_PORT", "587")) or "587")
    )
    smtp_username: str = field(default_factory=lambda: _clean_env(os.getenv("SMTP_USERNAME", "")))
    smtp_password: str = field(default_factory=lambda: os.getenv("SMTP_PASSWORD", ""))
    smtp_from: str = field(default_factory=lambda: _clean_env(os.getenv("SMTP_FROM", "")))
    smtp_tls: bool = field(
        default_factory=lambda: _clean_env(os.getenv("SMTP_TLS", "true")).lower() != "false"
    )
    # Neon Object Storage (S3-compatible, path-style) for direct browser uploads.
    aws_access_key_id: str = field(
        default_factory=lambda: _clean_env(os.getenv("AWS_ACCESS_KEY_ID", ""))
    )
    aws_secret_access_key: str = field(
        default_factory=lambda: _clean_env(os.getenv("AWS_SECRET_ACCESS_KEY", ""))
    )
    aws_endpoint_url_s3: str = field(
        default_factory=lambda: _clean_env(os.getenv("AWS_ENDPOINT_URL_S3", "")).rstrip("/")
    )
    aws_region: str = field(
        default_factory=lambda: _clean_env(os.getenv("AWS_REGION", "us-east-2")) or "us-east-2"
    )
    storage_bucket: str = field(
        default_factory=lambda: _clean_env(os.getenv("NEON_STORAGE_BUCKET", "uploads")) or "uploads"
    )
    storage_dir: Path = field(
        # On Vercel only /tmp is writable (and ephemeral): uploaded PDFs are
        # processed right after upload, with extracted text kept in Postgres.
        default_factory=lambda: Path(
            os.getenv(
                "STORAGE_DIR", "/tmp/recallos-books" if os.getenv("VERCEL") else "./data/books"
            )
        )
    )
    max_upload_mb: int = field(default_factory=lambda: int(os.getenv("MAX_UPLOAD_MB", "100")))
    max_pdf_pages: int = field(default_factory=lambda: int(os.getenv("MAX_PDF_PAGES", "1500")))
    embedding_model: str = field(
        default_factory=lambda: os.getenv("EMBEDDING_MODEL", "intfloat/multilingual-e5-small")
    )
    embedding_dim: int = 384
    chunk_tokens: int = 600
    chunk_overlap_tokens: int = 80
    retrieve_top_k: int = 6

    def __post_init__(self) -> None:
        origin = urlsplit(self.web_url)
        if (
            origin.scheme not in {"http", "https"}
            or not origin.hostname
            or origin.path
            or origin.query
            or origin.fragment
            or origin.username is not None
            or origin.password is not None
        ):
            raise ValueError(
                "WEB_URL must be an exact HTTP(S) origin without a path or credentials"
            )
        if self.app_env.strip().lower() == "production":
            if self.ai_provider_mode == "mock":
                raise RuntimeError("AI_PROVIDER_MODE=mock is forbidden in production")
            if (
                len(self.jwt_secret.strip()) < 32
                or self.jwt_secret.strip() == "dev-only-change-me-in-production"
            ):
                raise RuntimeError("Set a private JWT_SECRET (32+ characters) in production")
        if self.ai_provider_mode not in {"mock", "live"}:
            raise RuntimeError(f"Unknown AI_PROVIDER_MODE: {self.ai_provider_mode!r}")
        if self.trusted_proxy_hops < 0:
            raise RuntimeError("TRUSTED_PROXY_HOPS must be 0 or greater")

    @property
    def cors_origins(self) -> list[str]:
        if self.app_env.strip().lower() == "production":
            return [self.web_url]
        return list(dict.fromkeys([self.web_url, "http://localhost:3000", "http://127.0.0.1:3000"]))

    @property
    def is_mock_ai(self) -> bool:
        return self.ai_provider_mode == "mock"

    @property
    def email_enabled(self) -> bool:
        return bool(self.smtp_host and self.smtp_from)


@lru_cache
def get_settings() -> Settings:
    return Settings()
