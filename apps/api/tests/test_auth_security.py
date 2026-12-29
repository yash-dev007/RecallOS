"""Auth hardening: throttling, normalization, token validation, caching."""

import base64
import json
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.core import security
from app.core.ratelimit import SlidingWindowLimiter
from app.main import app
from app.routes import auth as auth_routes


def _b64(data: dict) -> str:
    raw = json.dumps(data, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _signed(header: dict, payload: dict, secret: str) -> str:
    signing_input = f"{_b64(header)}.{_b64(payload)}"
    return f"{signing_input}.{security._sign(secret, signing_input)}"


def _register(client: TestClient, email: str, password: str = "password123") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": "  Ada Lovelace  "},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_login_normalizes_email_and_is_not_cached():
    with TestClient(app) as client:
        _register(client, "normalize@example.org")
        response = client.post(
            "/api/v1/auth/login",
            json={"email": "  NORMALIZE@Example.ORG ", "password": "password123"},
        )
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["user"]["display_name"] == "Ada Lovelace"
        assert client.get("/api/v1/auth/login").status_code in {404, 405}


def test_login_is_throttled_after_repeated_failures(monkeypatch):
    monkeypatch.setattr(auth_routes, "_LOGIN_FAILURES", SlidingWindowLimiter(3, 60))
    monkeypatch.setattr(auth_routes, "_LOGIN_IP_FAILURES", SlidingWindowLimiter(10, 60))
    with TestClient(app) as client:
        _register(client, "throttle@example.org")
        for _ in range(3):
            bad = client.post(
                "/api/v1/auth/login",
                json={"email": "throttle@example.org", "password": "wrong-password"},
            )
            assert bad.status_code == 401
        blocked = client.post(
            "/api/v1/auth/login",
            json={"email": "throttle@example.org", "password": "password123"},
        )
        assert blocked.status_code == 429
        assert int(blocked.headers["retry-after"]) > 0
        assert blocked.headers["cache-control"] == "no-store"


def test_successful_login_clears_failed_attempt_count(monkeypatch):
    monkeypatch.setattr(auth_routes, "_LOGIN_FAILURES", SlidingWindowLimiter(3, 60))
    monkeypatch.setattr(auth_routes, "_LOGIN_IP_FAILURES", SlidingWindowLimiter(10, 60))
    with TestClient(app) as client:
        _register(client, "reset-limit@example.org")
        for _ in range(2):
            client.post(
                "/api/v1/auth/login",
                json={"email": "reset-limit@example.org", "password": "wrong-password"},
            )
        ok = client.post(
            "/api/v1/auth/login",
            json={"email": "reset-limit@example.org", "password": "password123"},
        )
        assert ok.status_code == 200
        for _ in range(2):
            bad = client.post(
                "/api/v1/auth/login",
                json={"email": "reset-limit@example.org", "password": "wrong-password"},
            )
            assert bad.status_code == 401


def test_oversized_password_is_rejected_without_echoing_input():
    with TestClient(app) as client:
        long_password = "p" * 129
        register = client.post(
            "/api/v1/auth/register",
            json={"email": "long@example.org", "password": long_password},
        )
        assert register.status_code == 422
        assert long_password not in register.text
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "long@example.org", "password": long_password},
        )
        assert login.status_code == 422
        assert long_password not in login.text


def test_duplicate_registration_does_not_confirm_email_exists():
    with TestClient(app) as client:
        _register(client, "duplicate@example.org")
        again = client.post(
            "/api/v1/auth/register",
            json={"email": "duplicate@example.org", "password": "password123"},
        )
        assert again.status_code == 409
        assert "already exists" not in again.json()["detail"].lower()


def test_logout_revokes_token_and_401_sets_www_authenticate():
    with TestClient(app) as client:
        token = _register(client, "revoke@example.org")["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
        after = client.get("/api/v1/me", headers=headers)
        assert after.status_code == 401
        assert after.headers["www-authenticate"] == "Bearer"
        assert after.headers["cache-control"] == "no-store"


def test_decode_token_rejects_unsupported_alg_and_malformed_payload():
    secret = "unit-test-secret"
    future = int(time.time()) + 600
    with pytest.raises(ValueError, match="unsupported"):
        security.decode_token(
            _signed({"alg": "none", "typ": "JWT"}, {"sub": "x", "exp": future}, secret), secret
        )
    with pytest.raises(ValueError, match="malformed"):
        security.decode_token(_signed({"alg": "HS256"}, ["not", "an", "object"], secret), secret)


def test_client_ip_ignores_client_supplied_forwarded_entries(monkeypatch):
    from starlette.requests import Request

    def make_request(xff: str) -> Request:
        headers = [(b"x-forwarded-for", xff.encode())] if xff else []
        return Request(
            {"type": "http", "headers": headers, "client": ("10.0.0.5", 1234)}
        )

    base = security.get_settings()
    monkeypatch.setattr(
        auth_routes, "get_settings", lambda: replace(base, trusted_proxy_hops=1)
    )
    # Leftmost values are client-controlled; only the proxy-appended rightmost counts.
    assert auth_routes._client_ip(make_request("1.2.3.4, 198.51.100.7")) == "198.51.100.7"
    assert auth_routes._client_ip(make_request("")) == "10.0.0.5"
    monkeypatch.setattr(
        auth_routes, "get_settings", lambda: replace(base, trusted_proxy_hops=0)
    )
    assert auth_routes._client_ip(make_request("1.2.3.4")) == "10.0.0.5"


def test_supabase_anon_role_token_is_rejected(monkeypatch):
    supabase_secret = "supabase-test-secret"
    settings = replace(
        security.get_settings(), supabase_jwt_secret=supabase_secret
    )
    monkeypatch.setattr(security, "get_settings", lambda: settings)
    anon = _signed(
        {"alg": "HS256", "typ": "JWT"},
        {"sub": "anon-user", "email": "anon@example.org", "role": "anon", "exp": int(time.time()) + 600},
        supabase_secret,
    )
    with TestClient(app) as client:
        response = client.get("/api/v1/me", headers={"Authorization": f"Bearer {anon}"})
        assert response.status_code == 401


def test_supabase_authenticated_token_provisions_profile(monkeypatch):
    supabase_secret = "supabase-test-secret"
    settings = replace(security.get_settings(), supabase_jwt_secret=supabase_secret)
    monkeypatch.setattr(security, "get_settings", lambda: settings)
    sub = "supabase-user-1"
    token = _signed(
        {"alg": "HS256", "typ": "JWT"},
        {
            "sub": sub,
            "email": "Supabase.Reader@Example.org",
            "role": "authenticated",
            "exp": int(time.time()) + 600,
        },
        supabase_secret,
    )
    with TestClient(app) as client:
        response = client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200, response.text
        assert response.json()["id"] == sub
        assert response.json()["email"] == "supabase.reader@example.org"
