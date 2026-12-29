from datetime import UTC, datetime, timedelta

from app.services.memory.sm2 import MemoryState, quality_from_score, review

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def test_quality_mapping():
    assert quality_from_score(95) == 5
    assert quality_from_score(80) == 4
    assert quality_from_score(65) == 3
    assert quality_from_score(50) == 2
    assert quality_from_score(30) == 1
    assert quality_from_score(5) == 0


def test_first_successes_interval_1_then_6():
    r1 = review(MemoryState(), 90, NOW)
    assert r1.repetitions == 1 and r1.interval_days == 1
    r2 = review(MemoryState(repetitions=1, interval_days=1), 90, NOW)
    assert r2.repetitions == 2 and r2.interval_days == 6
    assert r2.next_review_at == NOW + timedelta(days=6)


def test_failure_resets_and_resurfaces_soon():
    r = review(MemoryState(repetitions=4, interval_days=30), 30, NOW)
    assert r.quality == 1
    assert r.repetitions == 0 and r.lapses == 1
    # Sooner than a first success (1 day): failed items return within minutes.
    assert r.interval_days < 1
    assert r.next_review_at == NOW + timedelta(minutes=10)


def test_ease_factor_floor():
    state = MemoryState(ease_factor=1.35)
    for _ in range(5):
        result = review(state, 0, NOW)
        assert result.ease_factor >= 1.3
        state = MemoryState(
            repetitions=0, ease_factor=result.ease_factor, interval_days=1, lapses=state.lapses + 1
        )
