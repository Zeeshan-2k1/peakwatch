"""Business clock for the mock, same contract as backend/app/clock.py.

Duplicated on purpose: the mock is a separate service and must not import backend code.
DEMO_TIME_OF_DAY=HH:MM pins "now" to today's IST date at that time; SIM_SECONDS_PER_BLOCK=N
(with SIM_START) runs the same fast clock as the backend.
"""
import os
from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
BLOCK_SECONDS = 15 * 60  # one real meter block


def utc_now() -> datetime:
    return datetime.now(UTC)


def seconds_per_block() -> float | None:
    """Real seconds one 15-minute block takes in the fast test clock, or None when it is off."""
    value = os.getenv("SIM_SECONDS_PER_BLOCK")
    return float(value) if value else None


def now() -> datetime:
    fast = seconds_per_block()
    if fast:
        # Fast clock: the simulated day starts at IST midnight of the launch day and runs
        # 900/N times faster than real time. SIM_START (the real launch instant) is shared by
        # both services, so the backend and the mock agree on "now".
        start = os.getenv("SIM_START")
        if not start:
            raise RuntimeError("SIM_SECONDS_PER_BLOCK is set but SIM_START is missing; start with `make dev` or `make up`")
        launched = datetime.fromtimestamp(float(start), UTC)
        midnight = datetime.combine(launched.astimezone(IST).date(), time(0), IST)
        return (midnight + (utc_now() - launched) * (BLOCK_SECONDS / fast)).astimezone(UTC)
    pinned = os.getenv("DEMO_TIME_OF_DAY")
    if not pinned:
        return utc_now()
    today_ist = utc_now().astimezone(IST).date()
    hh, mm = (int(part) for part in pinned.split(":"))
    return datetime.combine(today_ist, time(hh, mm), IST).astimezone(UTC)
