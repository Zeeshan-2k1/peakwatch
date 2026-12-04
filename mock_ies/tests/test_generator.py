from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from mock_ies import generator

IST = ZoneInfo("Asia/Kolkata")
DAY = date(2026, 11, 19)
C = 1000.0  # contract kVA


def kva(b):
    return b.kvah * 4


def blocks(scenario, dirty=False, serial="MOCK-MTR-TEST", day=DAY):
    return generator.day_blocks(serial, day, C, scenario, dirty)


def present(bs):
    return [b for b in bs if b.kvah is not None]


def test_deterministic_same_inputs():
    assert blocks("NORMAL") == blocks("NORMAL")


def test_different_day_differs():
    assert blocks("NORMAL") != blocks("NORMAL", day=date(2026, 11, 18))


def test_always_96_blocks():
    for s in generator.SCENARIOS:
        assert len(blocks(s, dirty=True)) == 96


def test_shape_night_lt_day_and_lunch_dip():
    bs = blocks("NORMAL")
    assert kva(bs[8]) < kva(bs[44])      # 02:00 < 11:00
    assert kva(bs[54]) < kva(bs[44])     # 13:30 lunch dip < 11:00


def test_normal_under_80pct():
    assert max(kva(b) for b in blocks("NORMAL")) <= 0.80 * C


def test_near_limit_92_to_97pct():
    peak = max(kva(b) for b in blocks("NEAR_LIMIT"))
    assert 0.92 * C <= peak <= 0.97 * C


def test_breach_sustained_above_100pct():
    ks = [kva(b) for b in blocks("BREACH")]
    assert max(ks) <= 1.15 * C
    assert any(ks[i] > C and ks[i + 1] > C for i in range(95))


def test_missing_blocks_dirty_below_80pct_complete():
    bs = blocks("MISSING_BLOCKS", dirty=True)
    assert len(present(bs)) / 96 < 0.80
    assert any(b.estimated for b in bs)


def test_missing_blocks_clean_complete():
    bs = blocks("MISSING_BLOCKS", dirty=False)
    assert len(present(bs)) == 96
    assert not any(b.estimated for b in bs)


def test_spike_glitch_dirty_one_isolated_spike():
    ks = [kva(b) for b in blocks("SPIKE_GLITCH", dirty=True)]
    spikes = [i for i, k in enumerate(ks) if k >= 1.35 * C]
    assert spikes == [57]
    assert ks[56] <= 0.85 * C and ks[58] <= 0.85 * C


def test_spike_glitch_clean_normal():
    assert max(kva(b) for b in blocks("SPIKE_GLITCH", dirty=False)) <= 0.80 * C


def _ist(d, hh, mm):
    return datetime.combine(d, time(hh, mm), IST)


def test_elapsed_blocks():
    now = _ist(DAY, 20, 0)
    assert generator.elapsed_blocks(date(2026, 11, 18), now) == 96
    assert generator.elapsed_blocks(DAY, now) == 80
    assert generator.elapsed_blocks(DAY, _ist(DAY, 0, 10)) == 0
    assert generator.elapsed_blocks(date(2026, 11, 20), now) == 0


def _profile(md):
    return next(p for p in md if p["profileType"] == "INTERVAL")


def test_to_meter_data_count_limits_ids():
    md = generator.to_meter_data("did:web:x:meters:M1", DAY, blocks("NORMAL"), 80)
    ids = [i["id"] for i in _profile(md)["intervals"]]
    assert ids == list(range(80))
    assert _profile(md)["intervalPeriod"] == {"start": "2026-11-19T00:00:00+05:30", "duration": "PT15M"}


def test_to_meter_data_skips_missing_and_marks_estimated():
    bs = blocks("MISSING_BLOCKS", dirty=True)
    prof = _profile(generator.to_meter_data("did:web:x:meters:M1", DAY, bs, 96))
    ids = {i["id"] for i in prof["intervals"]}
    assert ids == {b.index for b in present(bs)}
    est = [i for i in prof["intervals"] if "overrides" in i]
    assert est and all(o["validationStatus"] == "ESTIMATED" for i in est for o in i["overrides"])
    assert {o["descriptorIndex"] for o in est[0]["overrides"]} == {0, 1}


def test_scenario_ranges_hold_across_days():
    # DEMO_TIME_OF_DAY moves the demo date daily, so the ranges must hold for any day.
    for offset in range(60):
        d = date.fromordinal(DAY.toordinal() - offset)
        assert max(kva(b) for b in blocks("NORMAL", day=d)) <= 0.80 * C
        assert 0.92 * C <= max(kva(b) for b in blocks("NEAR_LIMIT", day=d)) <= 0.97 * C
        assert C < max(kva(b) for b in blocks("BREACH", day=d)) <= 1.15 * C
