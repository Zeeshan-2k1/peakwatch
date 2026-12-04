from datetime import UTC, datetime, timedelta

import pytest

from app import clock


@pytest.fixture(autouse=True)
def no_fast_clock(monkeypatch):
    # A developer shell may export the fast clock; these tests set it explicitly when needed.
    monkeypatch.delenv("SIM_SECONDS_PER_BLOCK", raising=False)


def test_demo_time_of_day_pins_today_ist(monkeypatch):
    monkeypatch.setenv("DEMO_TIME_OF_DAY", "20:00")
    monkeypatch.setattr(clock, "utc_now", lambda: datetime(2026, 11, 29, 3, 0, tzinfo=UTC))
    assert clock.now() == datetime(2026, 11, 29, 14, 30, tzinfo=UTC)


def test_demo_time_uses_ist_date_after_utc_midnight_gap(monkeypatch):
    # 20:00 UTC on the 29th is already 01:30 IST on the 30th.
    monkeypatch.setenv("DEMO_TIME_OF_DAY", "20:00")
    monkeypatch.setattr(clock, "utc_now", lambda: datetime(2026, 11, 29, 20, 0, tzinfo=UTC))
    assert clock.now() == datetime(2026, 11, 30, 14, 30, tzinfo=UTC)


def test_unset_returns_utc_now(monkeypatch):
    monkeypatch.delenv("DEMO_TIME_OF_DAY", raising=False)
    fixed = datetime(2026, 11, 29, 3, 0, tzinfo=UTC)
    monkeypatch.setattr(clock, "utc_now", lambda: fixed)
    assert clock.now() == fixed


# --- fast simulated clock -------------------------------------------------------------
START = datetime(2026, 11, 30, 4, 30, tzinfo=UTC)  # real launch: 10:00 IST on 30 Nov


def _sim(monkeypatch, seconds_per_block, elapsed_s):
    monkeypatch.setenv("SIM_SECONDS_PER_BLOCK", str(seconds_per_block))
    monkeypatch.setenv("SIM_START", str(START.timestamp()))
    monkeypatch.setattr(clock, "utc_now", lambda: START + timedelta(seconds=elapsed_s))


def test_sim_starts_at_ist_midnight_of_launch_day(monkeypatch):
    _sim(monkeypatch, 15, 0)
    assert clock.now() == datetime(2026, 11, 29, 18, 30, tzinfo=UTC)  # 30 Nov 00:00 IST


def test_sim_one_block_per_n_real_seconds(monkeypatch):
    _sim(monkeypatch, 15, 30)  # 30 real s = 2 blocks = 30 simulated minutes
    assert clock.now() == datetime(2026, 11, 29, 19, 0, tzinfo=UTC)


def test_sim_rolls_into_the_next_day(monkeypatch):
    _sim(monkeypatch, 1, 97)  # 96 real s = a whole day at 1 s per block
    assert clock.now() == datetime(2026, 11, 30, 18, 45, tzinfo=UTC)  # 1 Dec 00:15 IST


def test_sim_overrides_demo_time_of_day(monkeypatch):
    monkeypatch.setenv("DEMO_TIME_OF_DAY", "20:00")
    _sim(monkeypatch, 15, 0)
    assert clock.now() == datetime(2026, 11, 29, 18, 30, tzinfo=UTC)


def test_sim_without_start_is_a_clear_error(monkeypatch):
    monkeypatch.setenv("SIM_SECONDS_PER_BLOCK", "15")
    monkeypatch.delenv("SIM_START", raising=False)
    with pytest.raises(RuntimeError, match="SIM_START"):
        clock.now()


def test_seconds_per_block(monkeypatch):
    monkeypatch.delenv("SIM_SECONDS_PER_BLOCK", raising=False)
    assert clock.seconds_per_block() is None
    monkeypatch.setenv("SIM_SECONDS_PER_BLOCK", "1.5")
    assert clock.seconds_per_block() == 1.5
