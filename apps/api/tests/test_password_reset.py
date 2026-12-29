"""Password reset: emailed single-use link, generic responses, throttling."""

from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from app.core import security
from app.core.ratelimit import SlidingWindowLimiter
from app.main import app
from app.routes import auth as auth_routes


def _fresh_limits(monkeypatch, forgot_limit: int = 10) -> None:
    monkeypatch.setattr(auth_routes, "_LOGIN_FAILURES", SlidingWindowLimiter(10, 60))
    monkeypatch.setattr(auth_routes, "_LOGIN_IP_FAILURES", SlidingWindowLimiter(40, 60))
    monkeypatch.setattr(auth_routes, "_REGISTER_ATTEMPTS", SlidingWindowLimiter(60, 60))
    monkeypatch.setattr(auth_routes, "_FORGOT_ATTEMPTS", SlidingWindowLimiter(forgot_limit, 60))
    monkeypatch.setattr(auth_routes, "_RESET_ATTEMPTS", SlidingWindowLimiter(30, 60))


def _register(client: TestClient, email: str, password: str) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": "Reset Tester"},
    )
    assert response.status_code == 201, response.text


def _capture_reset_emails(monkeypatch) -> list[tuple[str, str]]:
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(
        auth_routes,
        "send_password_reset_email",
        lambda to, link: sent.append((to, link)) or True,
    )
    return sent


def _token_from_link(link: str) -> str:
    return parse_qs(urlparse(link).query)["token"][0]


def test_forgot_password_emails_single_use_link_and_resets_password(monkeypatch):
    _fresh_limits(monkeypatch)
    sent = _capture_reset_emails(monkeypatch)
    with TestClient(app) as client:
        _register(client, "reset-flow@example.org", "oldpassword123")
        forgot = client.post(
            "/api/v1/auth/forgot-password", json={"email": "  RESET-FLOW@Example.org "}
        )
        assert forgot.status_code == 200, forgot.text
        assert forgot.headers["cache-control"] == "no-store"
        assert "If that email has an account" in forgot.json()["detail"]
        assert len(sent) == 1
        to, link = sent[0]
        assert to == "reset-flow@example.org"
        assert "/reset-password?token=" in link
        token = _token_from_link(link)

        reset = client.post(
            "/api/v1/auth/reset-password",
            json={"token": token, "password": "newpassword456"},
        )
        assert reset.status_code == 200, reset.text

        old = client.post(
            "/api/v1/auth/login",
            json={"email": "reset-flow@example.org", "password": "oldpassword123"},
        )
        assert old.status_code == 401
        new = client.post(
            "/api/v1/auth/login",
            json={"email": "reset-flow@example.org", "password": "newpassword456"},
        )
        assert new.status_code == 200, new.text

        # The link is bound to the old password hash, so it cannot be replayed.
        replay = client.post(
            "/api/v1/auth/reset-password",
            json={"token": token, "password": "anotherpassword789"},
        )
        assert replay.status_code == 400


def test_forgot_password_unknown_email_gets_same_answer_and_no_email(monkeypatch):
    _fresh_limits(monkeypatch)
    sent = _capture_reset_emails(monkeypatch)
    with TestClient(app) as client:
        unknown = client.post(
            "/api/v1/auth/forgot-password", json={"email": "nobody-here@example.org"}
        )
        assert unknown.status_code == 200
        assert unknown.json()["detail"] == (
            "If that email has an account, a password reset link is on its way."
        )
        assert sent == []


def test_reset_password_rejects_bad_expired_and_wrong_purpose_tokens(monkeypatch):
    _fresh_limits(monkeypatch)
    with TestClient(app) as client:
        _register(client, "reset-tokens@example.org", "oldpassword123")
        bad = client.post(
            "/api/v1/auth/reset-password",
            json={"token": "not-a-real-token", "password": "newpassword456"},
        )
        assert bad.status_code == 400
        assert "invalid or has expired" in bad.json()["detail"]

        # An ordinary session token must not work as a reset token.
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "reset-tokens@example.org", "password": "oldpassword123"},
        )
        session_token = login.json()["access_token"]
        wrong_purpose = client.post(
            "/api/v1/auth/reset-password",
            json={"token": session_token, "password": "newpassword456"},
        )
        assert wrong_purpose.status_code == 400

        # A token minted with an already-past expiry is rejected.
        monkeypatch.setattr(security, "PASSWORD_RESET_TTL_MINUTES", -1)
        user = client.get(
            "/api/v1/me", headers={"Authorization": f"Bearer {session_token}"}
        ).json()
        expired = security.create_password_reset_token(user["id"], "some-hash")
        monkeypatch.undo()
        _fresh_limits(monkeypatch)
        response = client.post(
            "/api/v1/auth/reset-password",
            json={"token": expired, "password": "newpassword456"},
        )
        assert response.status_code == 400


def test_forgot_password_is_throttled(monkeypatch):
    _fresh_limits(monkeypatch, forgot_limit=1)
    _capture_reset_emails(monkeypatch)
    with TestClient(app) as client:
        first = client.post(
            "/api/v1/auth/forgot-password", json={"email": "throttle-reset@example.org"}
        )
        assert first.status_code == 200
        second = client.post(
            "/api/v1/auth/forgot-password", json={"email": "throttle-reset@example.org"}
        )
        assert second.status_code == 429
        assert second.headers["cache-control"] == "no-store"
