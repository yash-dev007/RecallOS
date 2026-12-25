"""Stdlib JWT (HS256) + PBKDF2 password hashing. Supabase JWTs are also accepted
when SUPABASE_JWT_SECRET is configured (same HS256 verification)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.models import Profile, RevokedSession

_PBKDF2_ROUNDS = 210_000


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
    except (ValueError, TypeError):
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


def decode_token(token: str, secret: str) -> dict:
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("malformed token")
    signing_input = f"{parts[0]}.{parts[1]}"
    if not hmac.compare_digest(_sign(secret, signing_input), parts[2]):
        raise ValueError("bad signature")
    padded = parts[1] + "=" * (-len(parts[1]) % 4)
    payload = json.loads(base64.urlsafe_b64decode(padded))
    if int(payload.get("exp", 0)) <= int(time.time()):
        raise ValueError("token expired")
    return payload


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def get_current_user(request: Request, db: Session = Depends(get_db)) -> Profile:
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token")
    token = auth[7:]
    settings = get_settings()
    payload: dict | None = None
    secrets_to_try = [settings.jwt_secret]
    if settings.supabase_jwt_secret:
        secrets_to_try.append(settings.supabase_jwt_secret)
    for secret in secrets_to_try:
        try:
            payload = decode_token(token, secret)
            break
        except (ValueError, TypeError, json.JSONDecodeError):
            continue
    if payload is None or db.get(RevokedSession, token_digest(token)):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    request.state.token_expiry = int(payload["exp"])
    user_id = str(payload.get("sub", ""))
    user = db.get(Profile, user_id)
    if not user_id or (user is None and secret == settings.jwt_secret):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account unavailable")
    if user is None:
        # Supabase-issued identity: first login provisions a local profile row.
        email = str(payload.get("email", ""))
        if not email:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token has no identity")
        user = Profile(id=user_id, email=email)
        db.add(user)
        db.commit()
        db.refresh(user)
    return user
