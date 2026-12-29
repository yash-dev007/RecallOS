"""AI tutor + voice routes (spec §8.1, §5.2)."""

from __future__ import annotations

import asyncio
import hashlib
import re
import threading
import time
from collections import OrderedDict
from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.ratelimit import SlidingWindowLimiter
from app.core.security import decode_token, get_current_user, token_digest
from app.db.session import SessionLocal, get_db
from app.languages import LANGUAGE_PATTERN, SUPPORTED_LANGUAGES
from app.models import (
    AiUsageEvent,
    BookPage,
    Conversation,
    ConversationMessage,
    Profile,
    RevokedSession,
    VoiceSession,
)
from app.routes.books import owned_book
from app.schemas import SampleSpeakRequest, SpeakRequest, TutorRequest
from app.services.retrieval.retrieval import retrieve
from app.services.sarvam.client import SarvamUnavailable, get_sarvam_client, usage_event
from app.services.sarvam.samples import SAMPLE_TEXTS

router = APIRouter(tags=["tutor", "voice"])

_MODE_INSTRUCTIONS = {
    "explain": (
        "Explain the selected passage like an excited, joyful teacher talking to a "
        "student: start with an upbeat one-line hook, then explain the idea in "
        "simple lively steps with warm encouragement, and finish with 2-4 key "
        "terms. Use natural exclamation marks and a question or two to keep the "
        "energy up. Do not include page numbers or [page N] markers."
    ),
    "simplify": (
        "Explain the same material in much simpler, friendly language, preserving "
        "meaning. Use a cheerful, enthusiastic teacher voice with natural "
        "exclamations and no page markers."
    ),
    "example": (
        "Give one practical, concrete, everyday example that illustrates the passage "
        "in a friendly teacher voice. Do not include page numbers or [page N] markers."
    ),
    "discuss": (
        "Continue a short, friendly tutoring conversation about the passage in an "
        "encouraging teacher tone. Do not include page numbers or [page N] markers."
    ),
    "ask": (
        "Answer the user's question using only the passages, in a warm, encouraging "
        "teacher voice. Do not include page numbers or [page N] markers."
    ),
    "translate": "Translate the passage faithfully.",
}

# Models sometimes echo the [page N] labels used to ground the passages. Sources
# are returned separately, so strip inline markers from the visible reply.
_PAGE_MARKER = re.compile(
    r"[\[(]\s*(?:page|p\.?|पृष्ठ|पेज|पान|ಪುಟ|పేజీ|പേജ്|পৃষ্ঠা|પૃષ્ઠ|ପୃଷ୍ଠା|ਸਫ਼ਾ|பக்கம்)"
    r"\s*\d+(?:\s*[-–—,]\s*\d+)*\s*[\])]",
    re.IGNORECASE,
)


def _clean_tutor_text(text: str) -> str:
    cleaned = _PAGE_MARKER.sub("", text)
    cleaned = re.sub(r"[ \t]+([.,;:!?।॥])", r"\1", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\n[ \t]+", "\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _record_usage(db: Session, user_id: str, event: dict) -> None:
    db.add(AiUsageEvent(user_id=user_id, **event))
    db.commit()


def _context(db: Session, user: Profile, body: TutorRequest) -> tuple[str, list[dict]]:
    """Selected text wins; otherwise retrieve grounded passages from the book."""
    if body.book_id:
        owned_book(db, user, body.book_id)
    if body.text.strip():
        text = body.text.strip()
        if body.book_id and body.page:
            source = db.scalar(
                select(BookPage.text).where(
                    BookPage.book_id == body.book_id, BookPage.page_number == body.page
                )
            )
            if source and " ".join(text.split()) in " ".join(source.split()):
                return text, [{"page": body.page}]
        return text, []
    if not body.book_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Provide text or book_id")
    query = body.question or body.text or "main idea key concepts summary"
    chunks = retrieve(db, user.id, query, book_id=body.book_id, chapter_id=body.chapter_id)
    text = "\n\n".join(f"[page {c.page_start}] {c.text}" for c in chunks)
    refs = [{"chunk_id": c.id, "page": c.page_start} for c in chunks]
    return text, refs


@router.post("/tutor/{mode}")
def tutor(
    mode: str,
    body: TutorRequest,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    if mode not in _MODE_INSTRUCTIONS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown tutor mode")
    if mode == "ask" and not body.question.strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Enter a question first")
    body.mode = mode
    client = get_sarvam_client()
    started = time.monotonic()
    try:
        context, refs = _context(db, user, body)
        if body.text.strip() and refs and mode != "translate":
            context = f"[page {body.page}] {context}"
        if mode == "translate":
            result = client.translate(
                context,
                "auto" if client.settings.sarvam_translation_model == "mayura:v1" else "en-IN",
                body.language,
            )
        elif mode == "ask" and not body.text.strip():
            result = client.generate(
                [
                    {
                        "role": "user",
                        "content": f"Passages:\n{context}\n\nQuestion: {body.question}",
                    }
                ]
            )
        else:
            result = client.generate(
                [
                    {
                        "role": "user",
                        "content": (
                            f"{_MODE_INSTRUCTIONS[mode]} Reply in language {body.language}.\n"
                            f"Passages:\n{context}"
                            + (f"\n\nQuestion: {body.question}" if body.question else "")
                        ),
                    }
                ]
            )
    except SarvamUnavailable as exc:
        _record_usage(db, user.id, usage_event(f"tutor:{mode}", False, started))
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "Tutor unavailable right now. Please try again."
        ) from exc

    result = _clean_tutor_text(result) or result
    _record_usage(db, user.id, usage_event(f"tutor:{mode}", True, started))
    conversation = Conversation(
        user_id=user.id, book_id=body.book_id, mode=mode, language=body.language
    )
    db.add(conversation)
    db.flush()
    db.add(
        ConversationMessage(
            conversation_id=conversation.id,
            role="user",
            content=body.question or context[:500],
            source_refs=refs,
        )
    )
    db.add(
        ConversationMessage(
            conversation_id=conversation.id, role="assistant", content=result, source_refs=refs
        )
    )
    db.commit()
    return {
        "mode": mode,
        "language": body.language,
        "text": result,
        "source_references": refs,
        "ai_mode": "mock" if get_settings().is_mock_ai else "live",
    }


# Synthesis throttles: a short burst limit stops rapid double-clicks and a
# sustained window caps quota use per account. Identical text/language/voice
# results are served from a small LRU cache without consuming quota.
_SPEAK_BURST = SlidingWindowLimiter(limit=3, window_seconds=10)
_SPEAK_SUSTAINED = SlidingWindowLimiter(limit=20, window_seconds=5 * 60)
_SPEAK_CACHE: OrderedDict[str, bytes] = OrderedDict()
_SPEAK_CACHE_LOCK = threading.Lock()
_SPEAK_CACHE_MAX = 64
# Bound memory as well as entry count: WAV for long passages is tens of MB.
_SPEAK_CACHE_MAX_BYTES = 64 * 1024 * 1024
_SPEAK_CACHE_MAX_ENTRY_BYTES = 8 * 1024 * 1024


def _speak_cache_key(body: SpeakRequest) -> str:
    raw = f"{body.language}\0{body.speaker.strip()}\0{body.text}".encode()
    return hashlib.sha256(raw).hexdigest()


def _cache_get(key: str) -> bytes | None:
    with _SPEAK_CACHE_LOCK:
        audio = _SPEAK_CACHE.get(key)
        if audio is not None:
            _SPEAK_CACHE.move_to_end(key)
        return audio


def _cache_put(key: str, audio: bytes) -> None:
    if len(audio) > _SPEAK_CACHE_MAX_ENTRY_BYTES:
        return
    with _SPEAK_CACHE_LOCK:
        _SPEAK_CACHE.pop(key, None)
        _SPEAK_CACHE[key] = audio
        _SPEAK_CACHE.move_to_end(key)
        while (
            len(_SPEAK_CACHE) > _SPEAK_CACHE_MAX
            or sum(len(entry) for entry in _SPEAK_CACHE.values()) > _SPEAK_CACHE_MAX_BYTES
        ):
            _SPEAK_CACHE.popitem(last=False)


@router.post("/voice/speak")
def speak(
    body: SpeakRequest,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    key = _speak_cache_key(body)
    cached = _cache_get(key)
    if cached is not None:
        return Response(
            content=cached,
            media_type="audio/wav",
            headers={"X-TTS-Cache": "hit", "Cache-Control": "no-store"},
        )
    waits = [
        wait
        for limiter, key_ in (
            (_SPEAK_BURST, f"speak-burst:{user.id}"),
            (_SPEAK_SUSTAINED, f"speak:{user.id}"),
        )
        if (wait := limiter.retry_after(key_))
    ]
    if waits:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many audio requests. Please wait a moment and try again.",
            headers={"Retry-After": str(max(waits)), "Cache-Control": "no-store"},
        )
    _SPEAK_BURST.add(f"speak-burst:{user.id}")
    _SPEAK_SUSTAINED.add(f"speak:{user.id}")
    client = get_sarvam_client()
    started = time.monotonic()
    try:
        audio = client.synthesize(body.text, body.language, body.speaker)
    except SarvamUnavailable as exc:
        _record_usage(db, user.id, usage_event("tts", False, started))
        if not get_settings().is_mock_ai:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Speech generation failed") from exc
        # Mock mode: tell the frontend to use browser speechSynthesis.
        return JSONResponse(
            {
                "mode": "browser_tts_fallback",
                "text": body.text,
                "language": body.language,
                "detail": str(exc),
            }
        )
    _record_usage(db, user.id, usage_event("tts", True, started))
    _cache_put(key, audio)
    return Response(content=audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})


_SAMPLE_AUDIO: dict[str, bytes] = {}
_SAMPLE_LOCKS: dict[str, threading.Lock] = {}
_SAMPLE_LOCKS_GUARD = threading.Lock()
# After a failed synthesis, short-circuit retries so a public caller cannot
# hammer the upstream provider while it is down.
_SAMPLE_FAILED_UNTIL: dict[str, float] = {}
_SAMPLE_FAILURE_TTL_SECONDS = 30.0


def _sample_lock(language: str) -> threading.Lock:
    with _SAMPLE_LOCKS_GUARD:
        return _SAMPLE_LOCKS.setdefault(language, threading.Lock())


def _sample_fallback(text: str, language: str) -> JSONResponse:
    return JSONResponse(
        {
            "mode": "browser_tts_fallback",
            "text": text,
            "language": language,
            "detail": "Speech synthesis unavailable; using browser voice.",
        }
    )


@router.post("/voice/sample")
def speak_sample(body: SampleSpeakRequest):
    """Public landing-page narration, synthesized by Bulbul from fixed text.

    Audio is cached per language so visitors share one synthesis call per warm
    server. When live TTS is unavailable (or in mock mode) the JSON response
    tells the browser to fall back to speechSynthesis.
    """
    text = SAMPLE_TEXTS[body.language]
    audio = _SAMPLE_AUDIO.get(body.language)
    if audio is None:
        with _sample_lock(body.language):
            audio = _SAMPLE_AUDIO.get(body.language)
            if audio is None:
                if time.monotonic() < _SAMPLE_FAILED_UNTIL.get(body.language, 0.0):
                    return _sample_fallback(text, body.language)
                try:
                    audio = get_sarvam_client().synthesize(text, body.language)
                except SarvamUnavailable:
                    _SAMPLE_FAILED_UNTIL[body.language] = (
                        time.monotonic() + _SAMPLE_FAILURE_TTL_SECONDS
                    )
                    return _sample_fallback(text, body.language)
                _SAMPLE_AUDIO[body.language] = audio
    return Response(
        content=audio,
        media_type="audio/wav",
        headers={"Cache-Control": "public, max-age=86400"},
    )


# Speech-to-text throttles per account: recording uploads are cheap to send but
# expensive to transcribe, so cap bursts and sustained usage.
_DICTATE_BURST = SlidingWindowLimiter(limit=4, window_seconds=15)
_DICTATE_SUSTAINED = SlidingWindowLimiter(limit=30, window_seconds=10 * 60)
_STT_BURST = SlidingWindowLimiter(limit=6, window_seconds=15)
_STT_SUSTAINED = SlidingWindowLimiter(limit=40, window_seconds=10 * 60)


def _check_stt_limit(
    user_id: str, burst: SlidingWindowLimiter, sustained: SlidingWindowLimiter, prefix: str
) -> None:
    waits = [
        wait
        for limiter, key in (
            (burst, f"{prefix}-burst:{user_id}"),
            (sustained, f"{prefix}:{user_id}"),
        )
        if (wait := limiter.retry_after(key))
    ]
    if waits:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many transcription requests. Please wait a moment and try again.",
            headers={"Retry-After": str(max(waits)), "Cache-Control": "no-store"},
        )
    burst.add(f"{prefix}-burst:{user_id}")
    sustained.add(f"{prefix}:{user_id}")


@router.post("/voice/dictate")
def dictate(
    purpose: Literal["note", "question"],
    file: UploadFile = File(...),
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _check_stt_limit(user.id, _DICTATE_BURST, _DICTATE_SUSTAINED, "dictate")
    audio = file.file.read(10_000_001)
    if len(audio) > 10_000_000:
        raise HTTPException(413, "Recording exceeds 10 MB")
    if not audio:
        raise HTTPException(400, "Empty audio")
    client = get_sarvam_client()
    started = time.monotonic()
    try:
        text, degraded = client.dictate(audio, purpose)
    except SarvamUnavailable as exc:
        _record_usage(db, user.id, usage_event("dictate", False, started))
        raise HTTPException(502, "Dictation unavailable. Retry or type instead.") from exc
    _record_usage(db, user.id, usage_event("dictate", True, started))
    return {"text": text, "degraded": degraded, "ai_mode": "mock" if client.mock else "live"}


@router.post("/voice/transcribe")
def transcribe(
    file: UploadFile = File(...),
    language: str = Query("mr-IN", pattern=LANGUAGE_PATTERN),
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _check_stt_limit(user.id, _STT_BURST, _STT_SUSTAINED, "transcribe")
    limit = 10 * 1024 * 1024
    audio = file.file.read(limit + 1)
    if len(audio) > limit:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Recording exceeds 10 MB")
    if not audio:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Empty audio")
    client = get_sarvam_client()
    started = time.monotonic()
    try:
        text = client.transcribe(audio, file.filename or "answer.webm", language)
    except SarvamUnavailable as exc:
        _record_usage(db, user.id, usage_event("stt", False, started))
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "Transcription unavailable. Retry or type instead."
        ) from exc
    _record_usage(db, user.id, usage_event("stt", True, started))
    db.add(VoiceSession(user_id=user.id, language=language, transcript=text))
    db.commit()
    return {
        "transcript": text,
        "language": language,
        "ai_mode": "mock" if get_settings().is_mock_ai else "live",
        "editable": True,
    }


@router.websocket("/voice/stream")
async def voice_stream(ws: WebSocket) -> None:
    """Buffered streaming hook: client sends PCM chunks, then {"type":"end"}.

    Buffers audio for a single REST request. Partial events report bytes only.
    Auth via ?token= bearer-equivalent (browsers cannot set WS headers).
    """
    await ws.accept()
    token = ws.query_params.get("token", "")
    db = SessionLocal()
    try:
        try:
            payload = decode_token(token, get_settings().jwt_secret)
        except Exception:
            await ws.send_json({"type": "error", "detail": "unauthorized"})
            await ws.close(code=4401)
            return
        user_id = str(payload.get("sub", ""))
        if (
            not user_id
            or db.get(Profile, user_id) is None
            or db.get(RevokedSession, token_digest(token))
        ):
            await ws.close(code=4401)
            return
        language = ws.query_params.get("language", "mr-IN")
        if language not in SUPPORTED_LANGUAGES:
            await ws.send_json({"type": "error", "detail": "Unsupported language"})
            await ws.close(code=1008)
            return
        buffer = bytearray()
        await ws.send_json({"type": "ready", "language": language})
        while True:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            if msg.get("bytes"):
                if len(buffer) + len(msg["bytes"]) > 10 * 1024 * 1024:
                    await ws.close(code=1009)
                    return
                buffer.extend(msg["bytes"])
                await ws.send_json({"type": "partial", "bytes_received": len(buffer)})
            elif msg.get("text"):
                import json

                try:
                    control = json.loads(msg["text"])
                except json.JSONDecodeError:
                    continue
                if control.get("type") == "end":
                    if int(payload["exp"]) <= time.time() or db.get(
                        RevokedSession, token_digest(token)
                    ):
                        await ws.close(code=4401)
                        return
                    try:
                        _check_stt_limit(user_id, _STT_BURST, _STT_SUSTAINED, "stream")
                    except HTTPException as exc:
                        await ws.send_json({"type": "error", "detail": exc.detail})
                        continue
                    if not buffer:
                        await ws.send_json({"type": "error", "detail": "No audio received"})
                        continue
                    client = get_sarvam_client()
                    try:
                        # Sync STT (up to 120s) must not block the event loop.
                        text = await asyncio.to_thread(
                            client.transcribe, bytes(buffer), "stream.raw", language
                        )
                    except SarvamUnavailable:
                        await ws.send_json(
                            {"type": "error", "detail": "Transcription unavailable. Retry."}
                        )
                        continue
                    db.add(VoiceSession(user_id=user_id, language=language, transcript=text))
                    db.commit()
                    await ws.send_json({"type": "final", "transcript": text})
                    buffer.clear()
                    break
    except WebSocketDisconnect:
        pass
    finally:
        db.close()
        try:
            await ws.close()
        except RuntimeError:
            pass
