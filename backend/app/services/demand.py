"""Demand maths and status rules. Pure functions: no database, no clock, so they are easy to test.

Indian meters compute maximum demand as the highest block-average demand. A block's average
kVA is its apparent energy divided by its length: kVA = kVAh x 60 / 15 for 15-minute blocks.
MeterData/v0.6 INTERVAL gives kVAh per block, so that is used directly (no kW / power factor step).
"""
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app import config


def block_demand(energy_block: float, interval_minutes: int = config.INTERVAL_MINUTES) -> float:
    """Average power over a block from the energy used in it (kVAh -> kVA, kWh -> kW)."""
    return energy_block * 60 / interval_minutes


def peak_reading(readings: Iterable):
    """The reading with the highest kva_demand, ignoring MISSING blocks. Earliest wins a tie."""
    peak = None
    for r in readings:
        if r.validation_status == "MISSING" or r.kva_demand is None:
            continue
        if peak is None or r.kva_demand > peak.kva_demand:
            peak = r
    return peak


def max_demand_kva(readings: Iterable) -> float | None:
    peak = peak_reading(readings)
    return peak.kva_demand if peak else None


def utilisation_pct(max_kva: float, contract_kva: float) -> float:
    return max_kva / contract_kva * 100


def status_for(utilisation: float | None, warn_pct: float, breach_pct: float, peak_suspect: bool) -> str:
    """OK / WARNING / BREACH by threshold (inclusive), NO_DATA without readings.
    If the peak itself is a suspect reading, the alarm is marked unverified instead."""
    if utilisation is None:
        return "NO_DATA"
    if utilisation >= breach_pct:
        level = "BREACH"
    elif utilisation >= warn_pct:
        level = "WARNING"
    else:
        return "OK"
    return f"{level}_UNVERIFIED" if peak_suspect else level


def level_of(status: str) -> str | None:
    """Alert level behind a status: BREACH_UNVERIFIED -> BREACH, OK -> None."""
    for level in ("BREACH", "WARNING"):
        if status.startswith(level):
            return level
    return None


def business_date(tz: str, instant: datetime) -> date:
    return instant.astimezone(ZoneInfo(tz)).date()


def day_window(tz: str, day: date) -> tuple[datetime, datetime]:
    """[local midnight, next local midnight) of `day`, in UTC."""
    start = datetime.combine(day, time(0), ZoneInfo(tz))
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)


def billing_window(site, day: date) -> tuple[datetime, datetime]:
    """The billing period containing `day`, in UTC: the calendar month in the site's timezone.

    OWNER DECISION: real DISCOM billing cycles can start on another day (see the v0.6
    Customer.billingCycleDay field). Change only this function if they do.
    """
    tz = ZoneInfo(site.timezone)
    first = day.replace(day=1)
    next_first = (first + timedelta(days=32)).replace(day=1)
    return (datetime.combine(first, time(0), tz).astimezone(UTC),
            datetime.combine(next_first, time(0), tz).astimezone(UTC))


def billing_month_label(day: date) -> str:
    return day.strftime("%Y-%m")
