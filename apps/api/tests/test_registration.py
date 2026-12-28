from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError

from app.db.session import SessionLocal, engine
from app.main import app
from app.models import Profile


def test_registration_rolls_back_if_preferences_cannot_be_saved():
    payload = {"email": "rollback@example.org", "password": "registration-test"}

    def fail_preferences(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO user_preferences"):
            raise OperationalError(statement, parameters, Exception("internal database details"))

    with TestClient(app, raise_server_exceptions=False) as client:
        event.listen(engine, "before_cursor_execute", fail_preferences)
        try:
            response = client.post("/api/v1/auth/register", json=payload)
        finally:
            event.remove(engine, "before_cursor_execute", fail_preferences)
        assert response.status_code == 503
        assert "internal database details" not in response.text
        with SessionLocal() as db:
            assert db.scalar(select(Profile).where(Profile.email == payload["email"])) is None
        assert client.post("/api/v1/auth/register", json=payload).status_code == 201


def test_concurrent_registration_creates_one_usable_account():
    payload = {"email": "race@example.org", "password": "registration-test"}
    with TestClient(app, raise_server_exceptions=False) as client:
        with ThreadPoolExecutor(max_workers=3) as pool:
            responses = list(
                pool.map(lambda _: client.post("/api/v1/auth/register", json=payload), range(3))
            )
        assert sorted(r.status_code for r in responses) == [201, 409, 409]
        created = next(r.json() for r in responses if r.status_code == 201)
        assert not created["user"]["preferences"]["onboarded"]
        login = client.post("/api/v1/auth/login", json=payload)
        assert login.status_code == 200
        assert login.json()["user"]["id"] == created["user"]["id"]


def test_invalid_registration_is_rejected_without_echoing_credentials():
    payload = {"email": "valid@example.org", "password": "sample-only"}
    with TestClient(app) as client:
        for invalid in (
            {"password": "tiny"},
            {"email": "no-at-sign"},
            {"email": "two@@example.org"},
            {"email": "bad email@example.org"},
            {"email": "x" * 320 + "@example.org"},
            {"display_name": "a" * 121},
        ):
            response = client.post("/api/v1/auth/register", json=payload | invalid)
            assert response.status_code == 422
            assert all("input" not in issue for issue in response.json()["detail"])
        response = client.post("/api/v1/auth/login", json={"password": payload["password"]})
        assert response.status_code == 422
        assert payload["password"] not in response.text


def test_registration_normalizes_email_before_uniqueness_check():
    payload = {"email": "  Reader@Example.ORG ", "password": "sample-only"}
    with TestClient(app) as client:
        created = client.post("/api/v1/auth/register", json=payload)
        assert created.status_code == 201
        assert created.json()["user"]["email"] == "reader@example.org"
        payload["email"] = "reader@example.org"
        assert client.post("/api/v1/auth/register", json=payload).status_code == 409
