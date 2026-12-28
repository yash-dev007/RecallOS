from __future__ import annotations

from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

from app.languages import LANGUAGE_PATTERN

Language = Annotated[str, Field(pattern=LANGUAGE_PATTERN)]


class RegisterRequest(BaseModel):
    email: str
    password: str = Field(min_length=8)
    display_name: str = Field(default="", max_length=120)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        email = value.strip().lower()
        local, _, domain = email.partition("@")
        if (
            not local
            or not domain
            or "@" in domain
            or len(email) > 320
            or any(c.isspace() or not c.isprintable() for c in email)
            or any(
                not label.replace("-", "").isalnum() or label.startswith("-") or label.endswith("-")
                for label in domain.split(".")
            )
        ):
            raise ValueError("Enter a valid email address")
        return email


class LoginRequest(BaseModel):
    email: str
    password: str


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


class BookCreate(BaseModel):
    title: str = "Untitled"
    author: str = ""
    category: str = ""
    language: Language = "en-IN"
    text: str | None = Field(default=None, min_length=1, max_length=1_000_000)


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
    minutes: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    ended: bool = False
    page: int | None = Field(default=None, ge=1)


class AnnotationCreate(BaseModel):
    book_id: str
    kind: str  # bookmark | highlight | note
    page: int = 1
    quoted_text: str = ""
    body: str = ""
    color: str = "sage"


class TutorRequest(BaseModel):
    page: int | None = Field(default=None, ge=1)
    text: str = ""
    question: str = ""
    language: Language = "mr-IN"
    book_id: str | None = None
    chapter_id: str | None = None
    mode: str = "explain"  # explain | simplify | translate | example | ask | discuss


class SpeakRequest(BaseModel):
    text: str
    language: Language = "mr-IN"
    speaker: str = ""


class LearningSessionCreate(BaseModel):
    book_id: str
    chapter_id: str | None = None
    question_count: int = Field(default=5, ge=1)


class AnswerSubmit(BaseModel):
    question_id: str
    answer_text: str
    transcript: str = ""
    is_follow_up: bool = False
    parent_question_id: str | None = None
    idempotency_key: str = ""


class MemoryReviewRequest(BaseModel):
    concept_id: str
    score: float = Field(ge=0, le=100, allow_inf_nan=False)
    source: str = Field(default="manual", min_length=1, max_length=32)
    expected_version: int | None = Field(default=None, ge=1)


class RelationshipPatch(BaseModel):
    status: str  # accepted | rejected
