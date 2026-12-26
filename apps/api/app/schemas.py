from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field

from app.languages import LANGUAGE_PATTERN

Language = Annotated[str, Field(pattern=LANGUAGE_PATTERN)]


class RegisterRequest(BaseModel):
    email: str
    password: str = Field(min_length=8)
    display_name: str = ""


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
    tts_speaker: str | None = None
    timezone: str | None = None
    daily_goal_minutes: int | None = None
    onboarded: bool | None = None
    display_name: str | None = None


class BookCreate(BaseModel):
    title: str = "Untitled"
    author: str = ""
    category: str = ""
    language: Language = "en-IN"
    text: str | None = Field(default=None, min_length=1, max_length=1_000_000)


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
    score: float
    source: str = "manual"
    expected_version: int | None = None


class RelationshipPatch(BaseModel):
    status: str  # accepted | rejected
