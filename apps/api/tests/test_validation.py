import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.test_r1_flow import register


@pytest.fixture
def account():
    with TestClient(app) as client:
        headers = register(client, "validation@example.com")
        yield client, headers


def test_invalid_preferences_do_not_change_saved_values(account):
    client, headers = account
    before = client.get("/api/v1/me", headers=headers).json()
    for payload in (
        {"daily_goal_minutes": -10},
        {"daily_goal_minutes": 241},
        {"timezone": "Mars/Olympus"},
        {"timezone": ""},
        {"display_name": "x" * 121},
        {"tts_speaker": "x" * 65},
    ):
        response = client.patch("/api/v1/me/preferences", headers=headers, json=payload)
        assert response.status_code == 422, response.text
        assert client.get("/api/v1/me", headers=headers).json() == before

    for goal in (5, 240):
        response = client.patch(
            "/api/v1/me/preferences",
            headers=headers,
            json={"daily_goal_minutes": goal, "timezone": "UTC"},
        )
        assert response.status_code == 200
        assert response.json()["preferences"]["daily_goal_minutes"] == goal


@pytest.mark.parametrize("score", [-1, 101, "NaN", "Infinity", "-Infinity"])
def test_invalid_review_scores_are_rejected_before_lookup(score):
    with TestClient(app) as client:
        headers = register(client, f"review-{score}@example.com")
        response = client.post(
            "/api/v1/memory/review",
            headers=headers,
            json={"concept_id": "missing", "score": score},
        )
        assert response.status_code == 422, response.text
