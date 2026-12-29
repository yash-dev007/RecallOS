"""Identity routes. Local email/password dev auth; Supabase JWTs are accepted
by `get_current_user` when SUPABASE_JWT_SECRET is set (spec §11)."""

from __future__ import annotations

import hmac
import logging
import secrets
import time
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.ratelimit import SlidingWindowLimiter
from app.core.security import (
    create_access_token,
    create_password_reset_token,
    decode_token,
    get_current_user,
    hash_password,
    token_digest,
    verify_password,
)
from app.db.session import get_db
from app.models import (
    AiUsageEvent,
    Concept,
    Conversation,
    Profile,
    RevokedSession,
    UserPreference,
    VoiceSession,
)
from app.schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    PreferencesPatch,
    RegisterRequest,
    ResetPasswordRequest,
    VerifyEmailRequest,
)
from app.services.documents.pdf import remove_pdf
from app.services.mail import send_password_reset_email, send_verification_email

router = APIRouter(tags=["identity"])
logger = logging.getLogger(__name__)

# Failed logins are throttled per (IP, email) and, more loosely, per IP.
# Successful login clears the per-email counter.
_LOGIN_FAILURES = SlidingWindowLimiter(limit=10, window_seconds=15 * 60)
_LOGIN_IP_FAILURES = SlidingWindowLimiter(limit=40, window_seconds=15 * 60)
_REGISTER_ATTEMPTS = SlidingWindowLimiter(limit=60, window_seconds=60 * 60)
_VERIFY_ATTEMPTS = SlidingWindowLimiter(limit=60, window_seconds=60 * 60)
_RESEND_ATTEMPTS = SlidingWindowLimiter(limit=5, window_seconds=60 * 60)
_FORGOT_ATTEMPTS = SlidingWindowLimiter(limit=10, window_seconds=60 * 60)
_RESET_ATTEMPTS = SlidingWindowLimiter(limit=30, window_seconds=60 * 60)
# Verified when an account does not exist so response timing does not reveal it.
_DUMMY_HASH = hash_password("recallos-timing-dummy-password")


def _client_ip(request: Request) -> str:
    """Client address for throttling.

    Only the rightmost ``TRUSTED_PROXY_HOPS`` entries of ``X-Forwarded-For``
    were appended by our own proxies; anything to their left is client-supplied
    and ignored. With 0 hops the header is ignored entirely, so a directly
    reachable API cannot be rate-limit bypassed by spoofing it.
    """
    peer = request.client.host if request.client else "unknown"
    hops = get_settings().trusted_proxy_hops
    if hops <= 0:
        return peer
    forwarded = [
        part.strip()
        for part in request.headers.get("x-forwarded-for", "").split(",")
        if part.strip()
    ]
    if not forwarded:
        return peer
    return forwarded[-min(hops, len(forwarded))]


def _too_many(retry_after: int) -> HTTPException:
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        "Too many attempts. Please wait a few minutes and try again.",
        headers={"Retry-After": str(retry_after)},
    )


def _ensure_preferences(db: Session, user: Profile) -> UserPreference:
    pref = db.scalar(select(UserPreference).where(UserPreference.user_id == user.id))
    if pref is None:
        pref = UserPreference(user_id=user.id)
        db.add(pref)
        db.commit()
        db.refresh(pref)
    return pref


def _issue_verification(db: Session, user: Profile) -> str:
    """Mint a single-use verification token (only its hash is stored)."""
    token = secrets.token_urlsafe(32)
    user.verification_token_hash = token_digest(token)
    user.verification_expires_at = datetime.now(UTC) + timedelta(hours=24)
    db.commit()
    return token


def _send_verification(user: Profile, token: str) -> bool:
    link = f"{get_settings().web_url}/verify-email?token={token}"
    return send_verification_email(user.email, link)


def _profile_out(db: Session, user: Profile) -> dict:
    pref = _ensure_preferences(db, user)
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "email_verified": user.email_verified_at is not None,
        "has_mock_history": db.scalar(
            select(AiUsageEvent.id)
            .where(
                AiUsageEvent.user_id == user.id,
                AiUsageEvent.mode == "mock",
                AiUsageEvent.capability.in_(("questions", "evaluation")),
                AiUsageEvent.ok.is_(True),
            )
            .limit(1)
        )
        is not None,
        "preferences": {
            "book_language": pref.book_language,
            "explanation_language": pref.explanation_language,
            "answer_language": pref.answer_language,
            "tts_speaker": pref.tts_speaker,
            "timezone": pref.timezone,
            "daily_goal_minutes": pref.daily_goal_minutes,
            "onboarded": pref.onboarded,
        },
    }


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, request: Request, db: Session = Depends(get_db)) -> dict:
    retry = _REGISTER_ATTEMPTS.retry_after(_client_ip(request))
    if retry:
        raise _too_many(retry)
    _REGISTER_ATTEMPTS.add(_client_ip(request))
    email = body.email.lower()
    user = Profile(
        id=str(uuid.uuid4()),
        email=email,
        password_hash=hash_password(body.password),
        display_name=body.display_name,
        preferences=UserPreference(),
    )
    try:
        try:
            with db.begin():
                db.add(user)
                db.flush()
                profile = _profile_out(db, user)
                token = create_access_token(user.id, user.email)
        except IntegrityError:
            # Let the unique index arbitrate concurrent signups. Only report
            # a duplicate if this email actually exists after rollback.
            if db.scalar(select(Profile.id).where(Profile.email == email)):
                # Generic wording avoids confirming whether the email is registered.
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    "We couldn’t create an account with these details. "
                    "If you already have one, try logging in.",
                ) from None
            raise
    except SQLAlchemyError:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Registration is unavailable. Please try again later.",
        ) from None
    # Best-effort verification email; registration succeeds either way and
    # the app shows an unverified notice until the link is clicked.
    try:
        _send_verification(user, _issue_verification(db, user))
    except Exception:
        db.rollback()
    return {"access_token": token, "token_type": "bearer", "user": profile}


@router.post("/auth/verify-email")
def verify_email(
    body: VerifyEmailRequest, request: Request, db: Session = Depends(get_db)
) -> dict:
    retry = _VERIFY_ATTEMPTS.retry_after(_client_ip(request))
    if retry:
        raise _too_many(retry)
    _VERIFY_ATTEMPTS.add(_client_ip(request))
    user = db.scalar(
        select(Profile).where(Profile.verification_token_hash == token_digest(body.token))
    )
    expires = user.verification_expires_at if user else None
    if expires is not None and expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if user is None or expires is None or expires <= datetime.now(UTC):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This verification link is invalid or has expired. Sign in and resend a new one.",
        )
    user.email_verified_at = datetime.now(UTC)
    user.verification_token_hash = None
    user.verification_expires_at = None
    db.commit()
    return {"email_verified": True}


@router.post("/auth/resend-verification")
def resend_verification(
    user: Profile = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    if user.email_verified_at is not None:
        return {"email_verified": True, "sent": False}
    retry = _RESEND_ATTEMPTS.retry_after(user.id)
    if retry:
        raise _too_many(retry)
    _RESEND_ATTEMPTS.add(user.id)
    sent = _send_verification(user, _issue_verification(db, user))
    return {"email_verified": False, "sent": sent}


def _deliver_password_reset(email: str, token: str) -> None:
    link = f"{get_settings().web_url}/reset-password?token={token}"
    try:
        send_password_reset_email(email, link)
    except Exception:
        logger.exception("Password reset email delivery failed for %s", email)


@router.post("/auth/forgot-password")
def forgot_password(
    body: ForgotPasswordRequest,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict:
    """Email a reset link when the account exists; always answer the same way
    so the endpoint cannot be used to discover registered addresses."""
    retry = _FORGOT_ATTEMPTS.retry_after(_client_ip(request))
    if retry:
        raise _too_many(retry)
    _FORGOT_ATTEMPTS.add(_client_ip(request))
    user = db.scalar(select(Profile).where(Profile.email == body.email))
    if user is not None and user.password_hash:
        token = create_password_reset_token(user.id, user.password_hash)
        background.add_task(_deliver_password_reset, user.email, token)
    return {
        "status": "ok",
        "detail": "If that email has an account, a password reset link is on its way.",
    }


@router.post("/auth/reset-password")
def reset_password(
    body: ResetPasswordRequest, request: Request, db: Session = Depends(get_db)
) -> dict:
    retry = _RESET_ATTEMPTS.retry_after(_client_ip(request))
    if retry:
        raise _too_many(retry)
    _RESET_ATTEMPTS.add(_client_ip(request))
    invalid = HTTPException(
        status.HTTP_400_BAD_REQUEST,
        "This reset link is invalid or has expired. Request a new one.",
    )
    try:
        payload = decode_token(body.token, get_settings().jwt_secret)
    except (ValueError, TypeError):
        raise invalid from None
    if payload.get("purpose") != "password_reset":
        raise invalid
    user_id = payload.get("sub")
    user = db.get(Profile, user_id) if isinstance(user_id, str) else None
    expected = token_digest(user.password_hash)[:16] if user and user.password_hash else ""
    if (
        user is None
        or not user.password_hash
        or not hmac.compare_digest(str(payload.get("pwd", "")), expected)
    ):
        raise invalid
    user.password_hash = hash_password(body.password)
    db.commit()
    return {
        "status": "ok",
        "detail": "Password updated. You can log in with your new password.",
    }


@router.post("/auth/login")
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)) -> dict:
    ip = _client_ip(request)
    email_key = f"login:{ip}:{body.email}"
    ip_key = f"login-ip:{ip}"
    waits = [
        wait
        for key, limiter in ((email_key, _LOGIN_FAILURES), (ip_key, _LOGIN_IP_FAILURES))
        if (wait := limiter.retry_after(key))
    ]
    if waits:
        raise _too_many(max(waits))
    user = db.scalar(select(Profile).where(Profile.email == body.email))
    stored = user.password_hash if user and user.password_hash else _DUMMY_HASH
    valid = verify_password(body.password, stored)
    if user is None or not user.password_hash or not valid:
        _LOGIN_FAILURES.add(email_key)
        _LOGIN_IP_FAILURES.add(ip_key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    _LOGIN_FAILURES.reset(email_key)
    token = create_access_token(user.id, user.email)
    return {"access_token": token, "token_type": "bearer", "user": _profile_out(db, user)}


@router.post("/auth/logout", status_code=204)
def logout(
    request: Request, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)
):
    db.execute(delete(RevokedSession).where(RevokedSession.expires_at <= int(time.time())))
    digest = token_digest(request.state.token)
    db.merge(RevokedSession(digest=digest, expires_at=request.state.token_expiry))
    db.commit()


@router.get("/me")
def me(user: Profile = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return _profile_out(db, user)


@router.patch("/me/preferences")
def patch_preferences(
    body: PreferencesPatch,
    user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    pref = _ensure_preferences(db, user)
    for field in (
        "book_language",
        "explanation_language",
        "answer_language",
        "tts_speaker",
        "timezone",
        "daily_goal_minutes",
        "onboarded",
    ):
        value = getattr(body, field)
        if value is not None:
            setattr(pref, field, value)
    if body.display_name is not None:
        user.display_name = body.display_name
    db.commit()
    return _profile_out(db, user)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_me(user: Profile = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    files = [book.storage_path for book in user.books]
    for model in (Concept, Conversation, VoiceSession, AiUsageEvent, UserPreference):
        db.execute(delete(model).where(model.user_id == user.id))
    db.delete(user)
    db.commit()
    for path in files:
        remove_pdf(path)
