"""Stdlib JWT (HS256) + PBKDF2 password hashing. Supabase JWTs are also accepted
when SUPABASE_JWT_SECRET is configured (same HS256 verification)."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.models import Profile, RevokedSession

_PBKDF2_ROUNDS = 210_000
PASSWORD_RESET_TTL_MINUTES = 30


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ROUNDS)
    return f"pbkdf2${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_b64, digest_b64 = stored.split("$", 2)
        expected = base64.b64decode(digest_b64)
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), base64.b64decode(salt_b64), _PBKDF2_ROUNDS
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, binascii.Error):
        return False


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _sign(secret: str, signing_input: str) -> str:
    sig = hmac.new(secret.encode(), signing_input.encode(), hashlib.sha256).digest()
    return _b64url(sig)


def create_access_token(user_id: str, email: str) -> str:
    settings = get_settings()
    issued = int(time.time())
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64url(
        json.dumps(
            {
                "sub": user_id,
                "email": email,
                "iat": issued,
                "jti": secrets.token_hex(16),
                "exp": issued + settings.jwt_ttl_minutes * 60,
            },
            separators=(",", ":"),
        ).encode()
    )
    signing_input = f"{header}.{payload}"
    return f"{signing_input}.{_sign(settings.jwt_secret, signing_input)}"


def create_password_reset_token(user_id: str, password_hash: str) -> str:
    """Short-lived reset token bound to the current password hash.

    The token is stateless (no extra columns needed); because it embeds a
    digest of the current password hash, changing the password invalidates it
    immediately, so a link cannot be replayed.
    """
    settings = get_settings()
    issued = int(time.time())
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64url(
        json.dumps(
            {
                "sub": user_id,
                "purpose": "password_reset",
                "pwd": token_digest(password_hash)[:16],
                "iat": issued,
                "jti": secrets.token_hex(16),
                "exp": issued + PASSWORD_RESET_TTL_MINUTES * 60,
            },
            separators=(",", ":"),
        ).encode()
    )
    signing_input = f"{header}.{payload}"
    return f"{signing_input}.{_sign(settings.jwt_secret, signing_input)}"


def decode_token(token: str, secret: str) -> dict:
    parts = token.split(".")
    if len(parts) != 3 or not all(parts):
        raise ValueError("malformed token")
    signing_input = f"{parts[0]}.{parts[1]}"
    if not hmac.compare_digest(_sign(secret, signing_input), parts[2]):
        raise ValueError("bad signature")
    try:
        header = json.loads(base64.urlsafe_b64decode(parts[0] + "=" * (-len(parts[0]) % 4)))
        payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
    except (ValueError, binascii.Error) as exc:
        raise ValueError("malformed token") from exc
    if not isinstance(header, dict) or header.get("alg") != "HS256":
        raise ValueError("unsupported token")
    if not isinstance(payload, dict):
        raise ValueError("malformed token")  # noqa: TRY004 - callers catch ValueError
    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or isinstance(exp, bool) or int(exp) <= int(time.time()):
        raise ValueError("token expired")
    return payload


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _unauthorized(detail: str = "Invalid or expired token") -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        detail,
        headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
    )


def get_current_user(request: Request, db: Session = Depends(get_db)) -> Profile:
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise _unauthorized("Missing bearer token")
    token = auth[7:].strip()
    if not token:
        raise _unauthorized("Missing bearer token")
    settings = get_settings()
    payload: dict | None = None
    source = ""
    candidates = [("local", settings.jwt_secret)]
    if settings.supabase_jwt_secret:
        candidates.append(("supabase", settings.supabase_jwt_secret))
    for kind, secret in candidates:
        try:
            decoded = decode_token(token, secret)
        except (ValueError, TypeError, json.JSONDecodeError):
            continue
        # Supabase's public anon key is signed with the same secret; only
        # verified authenticated users may provision or access a profile.
        if kind == "supabase" and decoded.get("role") != "authenticated":
            continue
        payload = decoded
        source = kind
        break
    if payload is None or db.get(RevokedSession, token_digest(token)):
        raise _unauthorized()
    request.state.token_expiry = int(payload["exp"])
    request.state.token = token
    user_id = payload.get("sub")
    if not isinstance(user_id, str) or not user_id:
        raise _unauthorized("Account unavailable")
    user = db.get(Profile, user_id)
    if user is None and source == "local":
        raise _unauthorized("Account unavailable")
    if user is None:
        # Supabase-issued identity: first login provisions a local profile row.
        email = payload.get("email")
        if not isinstance(email, str) or not email.strip():
            raise _unauthorized("Token has no identity")
        # Supabase confirms email ownership itself; mirror that into our
        # verification flag when its JWT carries the confirmation claim.
        user = Profile(
            id=user_id,
            email=email.strip().lower(),
            email_verified_at=datetime.now(UTC) if payload.get("email_confirmed_at") else None,
        )
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            user = db.get(Profile, user_id)
            if user is None:
                raise _unauthorized("Account unavailable") from None
        else:
            db.refresh(user)
    return user
