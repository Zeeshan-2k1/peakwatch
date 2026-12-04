"""The mock's clock must agree with the backend's, so both sides see the same 'now'."""
from datetime import UTC, datetime, timedelta

from mock_ies import clock

START = datetime(2026, 11, 30, 4, 30, tzinfo=UTC)


def test_sim_matches_backend_formula(monkeypatch):
    monkeypatch.setenv("SIM_SECONDS_PER_BLOCK", "15")
    monkeypatch.setenv("SIM_START", str(START.timestamp()))
    monkeypatch.setattr(clock, "utc_now", lambda: START + timedelta(seconds=30))
    assert clock.now() == datetime(2026, 11, 29, 19, 0, tzinfo=UTC)  # 30 Nov 00:30 IST


def test_demo_time_of_day_still_works(monkeypatch):
    monkeypatch.delenv("SIM_SECONDS_PER_BLOCK", raising=False)
    monkeypatch.setenv("DEMO_TIME_OF_DAY", "20:00")
    monkeypatch.setattr(clock, "utc_now", lambda: START)
    assert clock.now() == datetime(2026, 11, 30, 14, 30, tzinfo=UTC)
