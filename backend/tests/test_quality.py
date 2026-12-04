from datetime import UTC, date, datetime

from app.services import quality

OK, EST, MISS = "OK", "ESTIMATED", "MISSING"
TZ = "Asia/Kolkata"


def test_complete_day_good():
    m = quality.quality_metrics([OK] * 96, set())
    assert (m.expected, m.valid, m.missing, m.completeness) == (96, 96, 0, 1.0)
    assert quality.grade(m) == "GOOD"


def test_ten_pct_missing_fair():
    statuses = [MISS if i % 10 == 0 else OK for i in range(96)]  # 10 missing, spread out
    m = quality.quality_metrics(statuses, set())
    assert m.missing == 10 and round(m.completeness, 3) == 0.896
    assert m.longest_gap == 1
    assert quality.grade(m) == "FAIR"


def test_long_gap():
    statuses = [OK] * 32 + [MISS] * 24 + [OK] * 40
    m = quality.quality_metrics(statuses, set())
    assert m.longest_gap == 24
    assert quality.grade(m) == "POOR"


def test_estimated_heavy_counts():
    m = quality.quality_metrics([EST] * 40 + [OK] * 56, set())
    assert m.estimated == 40 and m.valid == 96
    assert quality.grade(m) == "GOOD"  # estimated share is reported, not graded (spec 16.2)


def test_one_suspect_is_poor():
    assert quality.grade(quality.quality_metrics([OK] * 96, {57})) == "POOR"


def test_empty_expected_counts_as_complete():
    assert quality.quality_metrics([], set()).completeness == 1.0


def test_lone_spike_flagged():
    assert quality.find_spikes([70, 70, 140, 70, 70], warn_kva=90) == {2}


def test_sustained_rise_not_flagged():
    assert quality.find_spikes([70, 105, 110, 112, 108, 70], warn_kva=90) == set()


def test_spike_below_warn_not_flagged():
    assert quality.find_spikes([20, 20, 60, 20], warn_kva=90) == set()


def test_spike_edge_uses_one_neighbour():
    assert quality.find_spikes([140, 70], warn_kva=90) == {0}


def test_spike_next_to_missing():
    assert quality.find_spikes([None, 140, None], warn_kva=90) == set()


def test_elapsed_blocks_today_20h_is_80():
    now = datetime(2026, 11, 20, 14, 30, tzinfo=UTC)  # 20:00 IST
    assert quality.elapsed_blocks(date(2026, 11, 20), TZ, now) == 80
    assert quality.elapsed_blocks(date(2026, 11, 19), TZ, now) == 96
    assert quality.elapsed_blocks(date(2026, 11, 21), TZ, now) == 0


def test_day_complete_boundary():
    midnight = datetime(2026, 11, 20, 18, 30, tzinfo=UTC)  # 2026-11-21 00:00 IST
    assert quality.is_day_complete(date(2026, 11, 20), TZ, midnight) is True
    assert quality.is_day_complete(date(2026, 11, 20), TZ, midnight.replace(second=0, minute=29, hour=18)) is False
