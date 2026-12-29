from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app import main
from app.core.config import Settings


def test_readiness_reports_database_outage_without_leaking_details(monkeypatch):
    with TestClient(main.app) as client:
        assert client.get("/api/v1/health/ready").status_code == 200

        def unavailable():
            raise RuntimeError("private database connection details")

        monkeypatch.setattr(main.engine, "connect", unavailable)
        response = client.get("/api/v1/health/ready")
        assert response.status_code == 503
        assert response.json()["database"] == "unavailable"
        assert "private" not in response.text
        assert client.get("/api/v1/health/live").status_code == 200


def test_configured_web_origin_is_allowed_and_unknown_origins_are_blocked(monkeypatch):
    monkeypatch.setenv("WEB_URL", "https://study.example.com/")
    settings = Settings()
    assert "https://study.example.com" in settings.cors_origins
    middleware = next(m for m in main.app.user_middleware if m.cls.__name__ == "CORSMiddleware")
    monkeypatch.setitem(middleware.kwargs, "allow_origins", settings.cors_origins)
    monkeypatch.setattr(main.app, "middleware_stack", None)
    with TestClient(main.app) as client:
        for origin, code in [
            ("https://study.example.com", 200),
            ("https://unknown.example.com", 400),
        ]:
            response = client.options(
                "/api/v1/me",
                headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
            )
            assert response.status_code == code
            assert response.headers.get("access-control-allow-origin") == (
                origin if code == 200 else None
            )
    # A later client must rebuild middleware after the monkeypatch restores its options.
    main.app.middleware_stack = None
    production = replace(
        settings,
        app_env="production",
        ai_provider_mode="live",
        jwt_secret="test-private-key-with-thirty-two-chars",
    )
    assert production.cors_origins == ["https://study.example.com"]


@pytest.mark.parametrize(
    "origin",
    ["*", "ftp://example.com", "https://example.com/path", "https://user:pass@example.com", ""],
)
def test_web_url_requires_an_exact_http_origin(monkeypatch, origin):
    monkeypatch.setenv("WEB_URL", origin)
    with pytest.raises(ValueError, match="WEB_URL"):
        Settings()
