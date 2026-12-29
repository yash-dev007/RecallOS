from __future__ import annotations

import re
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

from app.languages import LANGUAGE_PATTERN

Language = Annotated[str, Field(pattern=LANGUAGE_PATTERN)]

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_SPEAKER_PATTERN = re.compile(r"^[a-z0-9_]{1,64}$")


def _normalize_email(value: str) -> str:
    email = value.strip().lower()
    local, _, domain = email.partition("@")
    labels = domain.split(".")
    if (
        not local
        or not domain
        or "@" in domain
        or len(email) > 320
        or len(local) > 64
        or "." not in domain
        or any(c.isspace() or not c.isprintable() for c in email)
        or any(
            not label
            or len(label) > 63
            or not label.replace("-", "").isalnum()
            or label.startswith("-")
            or label.endswith("-")
            for label in labels
        )
        or len(labels[-1]) < 2
    ):
        raise ValueError("Enter a valid email address")
    return email


def _clean_display_name(value: str) -> str:
    value = value.strip()
    if _CONTROL_CHARS.search(value):
        raise ValueError("Name contains unsupported characters")
    return value


class RegisterRequest(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(default="", max_length=120)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return _normalize_email(value)

    @field_validator("display_name")
    @classmethod
    def clean_display_name(cls, value: str) -> str:
        return _clean_display_name(value)


class LoginRequest(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        # Lenient on purpose: accounts created before the stricter registration
        # rules must still be able to log in. An unknown address simply fails
        # verification with the same generic 401.
        return value.strip().lower()


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=1, max_length=200)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(max_length=320)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return _normalize_email(value)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=1, max_length=2000)
    password: str = Field(min_length=8, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: dict


class PreferencesPatch(BaseModel):
    book_language: Language | None = None
    explanation_language: Language | None = None
    answer_language: Language | None = None
    tts_speaker: str | None = Field(default=None, max_length=64)
    timezone: str | None = Field(default=None, max_length=64)
    daily_goal_minutes: int | None = Field(default=None, ge=5, le=240)
    onboarded: bool | None = None
    display_name: str | None = Field(default=None, max_length=120)

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                ZoneInfo(value)
            except (ValueError, ZoneInfoNotFoundError) as exc:
                raise ValueError("Choose a valid IANA timezone") from exc
        return value

    @field_validator("display_name")
    @classmethod
    def clean_display_name(cls, value: str | None) -> str | None:
        return None if value is None else _clean_display_name(value)

    @field_validator("tts_speaker")
    @classmethod
    def valid_speaker(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if value and not _SPEAKER_PATTERN.fullmatch(value):
            raise ValueError("Choose a valid Bulbul voice")
        return value


class BookCreate(BaseModel):
    title: str = Field(default="Untitled", max_length=500)
    author: str = Field(default="", max_length=300)
    category: str = Field(default="", max_length=120)
    language: Language = "en-IN"
    text: str | None = Field(default=None, min_length=1, max_length=1_000_000)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        value = value.strip()
        return value or "Untitled"


class UploadUrlRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)


class UploadCompleteRequest(BaseModel):
    key: str = Field(min_length=1, max_length=1024)
    filename: str = Field(min_length=1, max_length=255)
    language: Language = "en-IN"


class ManualText(BaseModel):
    text: str = Field(min_length=1, max_length=1_000_000)
    page: int = Field(default=1, ge=1)


class ReadingSessionCreate(BaseModel):
    book_id: str


class ReadingSessionPatch(BaseModel):
    pages_read: int | None = Field(default=None, ge=0)
    minutes: float | None = Field(default=None, ge=0, le=1440, allow_inf_nan=False)
    ended: bool = False
    page: int | None = Field(default=None, ge=1)


class AnnotationCreate(BaseModel):
    book_id: str
    kind: str  # bookmark | highlight | note
    page: int = Field(default=1, ge=1)
    quoted_text: str = Field(default="", max_length=5000)
    body: str = Field(default="", max_length=10000)
    color: str = Field(default="sage", max_length=32)


class TutorRequest(BaseModel):
    page: int | None = Field(default=None, ge=1)
    text: str = Field(default="", max_length=20_000)
    question: str = Field(default="", max_length=2000)
    language: Language = "mr-IN"
    book_id: str | None = None
    chapter_id: str | None = None
    mode: str = "explain"  # explain | simplify | translate | example | ask | discuss


class SpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)
    language: Language = "mr-IN"
    speaker: str = Field(default="", max_length=64)

    @field_validator("text")
    @classmethod
    def non_blank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Enter some text to speak")
        return value

    @field_validator("speaker")
    @classmethod
    def valid_speaker(cls, value: str) -> str:
        value = value.strip()
        if value and not _SPEAKER_PATTERN.fullmatch(value):
            raise ValueError("Choose a valid Bulbul voice")
        return value


class SampleSpeakRequest(BaseModel):
    language: Language = "en-IN"


class LearningSessionCreate(BaseModel):
    book_id: str
    chapter_id: str | None = None
    question_count: int = Field(default=5, ge=1, le=20)


class AnswerSubmit(BaseModel):
    question_id: str
    answer_text: str = Field(max_length=20_000)
    transcript: str = Field(default="", max_length=20_000)
    is_follow_up: bool = False
    parent_question_id: str | None = None
    idempotency_key: str = Field(default="", max_length=128)


class MemoryReviewRequest(BaseModel):
    concept_id: str
    score: float = Field(ge=0, le=100, allow_inf_nan=False)
    source: str = Field(default="manual", min_length=1, max_length=32)
    expected_version: int | None = Field(default=None, ge=1)


class RelationshipPatch(BaseModel):
    status: str  # accepted | rejected
