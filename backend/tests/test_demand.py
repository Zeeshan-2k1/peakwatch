from datetime import UTC, date, datetime
from types import SimpleNamespace as NS

from app.services import demand

SITE = NS(timezone="Asia/Kolkata")


def test_block_demand():
    assert demand.block_demand(250.0) == 1000.0  # 250 kVAh in 15 min = 1000 kVA


def test_status_boundaries():
    s = lambda u: demand.status_for(u, 90, 100, False)  # noqa: E731
    assert s(89.999) == "OK"
    assert s(90.0) == "WARNING"
    assert s(99.999) == "WARNING"
    assert s(100.0) == "BREACH"
    assert s(None) == "NO_DATA"


def test_status_unverified():
    assert demand.status_for(100.0, 90, 100, True) == "BREACH_UNVERIFIED"
    assert demand.status_for(95.0, 90, 100, True) == "WARNING_UNVERIFIED"
    assert demand.status_for(50.0, 90, 100, True) == "OK"


def test_level_of():
    assert demand.level_of("BREACH_UNVERIFIED") == "BREACH"
    assert demand.level_of("WARNING") == "WARNING"
    assert demand.level_of("OK") is None and demand.level_of("NO_DATA") is None


def test_peak_ignores_missing_and_takes_earliest_tie():
    rows = [
        NS(kva_demand=None, validation_status="MISSING", n=0),
        NS(kva_demand=900.0, validation_status="OK", n=1),
        NS(kva_demand=950.0, validation_status="ESTIMATED", n=2),
        NS(kva_demand=950.0, validation_status="OK", n=3),
    ]
    assert demand.peak_reading(rows).n == 2
    assert demand.max_demand_kva(rows) == 950.0
    assert demand.peak_reading([]) is None and demand.max_demand_kva([]) is None


def test_utilisation_pct():
    assert demand.utilisation_pct(950.0, 1000.0) == 95.0


def test_billing_window_ist_vs_utc():
    assert demand.billing_window(SITE, date(2026, 12, 1)) == (
        datetime(2026, 11, 30, 18, 30, tzinfo=UTC), datetime(2026, 12, 31, 18, 30, tzinfo=UTC))


def test_billing_window_month_end():
    assert demand.billing_window(SITE, date(2026, 11, 30)) == (
        datetime(2026, 10, 31, 18, 30, tzinfo=UTC), datetime(2026, 11, 30, 18, 30, tzinfo=UTC))


def test_business_date_across_utc_midnight():
    assert demand.business_date("Asia/Kolkata", datetime(2026, 11, 30, 19, 0, tzinfo=UTC)) == date(2026, 12, 1)


def test_day_window_and_label():
    assert demand.day_window("Asia/Kolkata", date(2026, 11, 19)) == (
        datetime(2026, 11, 18, 18, 30, tzinfo=UTC), datetime(2026, 11, 19, 18, 30, tzinfo=UTC))
    assert demand.billing_month_label(date(2026, 11, 19)) == "2026-11"
