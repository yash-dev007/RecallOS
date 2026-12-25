import pytest

from app.core import security
from app.core.config import Settings


def test_default_session_lasts_thirty_days(monkeypatch):
    monkeypatch.delenv("JWT_TTL_MINUTES", raising=False)
    settings = Settings()
    monkeypatch.setattr(security, "get_settings", lambda: settings)
    now = 1700000000
    monkeypatch.setattr(security.time, "time", lambda: now)
    token = security.create_access_token("reader", "reader@example.com")
    now += 30 * 86400 - 1
    assert security.decode_token(token, settings.jwt_secret)["sub"] == "reader"
    now += 1
    with pytest.raises(ValueError, match="expired"):
        security.decode_token(token, settings.jwt_secret)
