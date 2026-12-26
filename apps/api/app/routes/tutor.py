"""AI tutor + voice routes (spec §8.1, §5.2)."""

from __future__ import annotations

import time
from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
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
from app.schemas import SpeakRequest, TutorRequest
from app.services.retrieval.retrieval import retrieve
from app.services.sarvam.client import SarvamUnavailable, get_sarvam_client, usage_event

router = APIRouter(tags=["tutor", "voice"])

_MODE_INSTRUCTIONS = {
    "explain": "Explain the selected passage clearly, then give the key terms.",
    "simplify": "Explain the same material in much simpler language, preserving meaning.",
    "example": "Give one practical, concrete example that illustrates the passage.",
    "discuss": "Continue a short tutoring conversation about the passage.",
    "ask": "Answer the user's question using only the passages.",
    "translate": "Translate the passage faithfully.",
}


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
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc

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


@router.post("/voice/speak")
def speak(
    body: SpeakRequest,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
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
    from fastapi.responses import Response

    return Response(content=audio, media_type="audio/wav")


@router.post("/voice/dictate")
def dictate(
    purpose: Literal["note", "question"],
    file: UploadFile = File(...),
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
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
async def transcribe(
    file: UploadFile = File(...),
    language: str = Query("mr-IN", pattern=LANGUAGE_PATTERN),
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    limit = 10 * 1024 * 1024
    audio = await file.read(limit + 1)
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
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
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
                    client = get_sarvam_client()
                    try:
                        text = client.transcribe(bytes(buffer), "stream.raw", language)
                    except SarvamUnavailable as exc:
                        await ws.send_json({"type": "error", "detail": str(exc)})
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
