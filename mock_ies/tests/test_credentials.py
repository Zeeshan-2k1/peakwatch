from datetime import UTC, datetime, timedelta

from mock_ies import credentials, scenarios

DISCOM = scenarios.DISCOMS[0]
METER = f"{DISCOM['id']}:meters:MOCK-MTR-GJ-0001"
NOW = datetime(2026, 11, 20, 14, 30, tzinfo=UTC)
FROM = NOW - timedelta(days=90)
DAY_START = datetime(2026, 11, 18, 18, 30, tzinfo=UTC)  # 2026-11-19 00:00 IST
DAY_END = DAY_START + timedelta(days=1)


def vc():
    return credentials.issue(DISCOM, "peakwatch.mock-bap.example", METER, FROM, 180, NOW)


def test_issue_then_verify_ok():
    assert credentials.verify(vc(), METER, DAY_START, DAY_END, NOW) is None


def test_issued_shape_matches_official_example():
    c = vc()
    assert c["type"] == ["VerifiableCredential", "MeterDataRequestCredential"]
    assert c["issuer"]["id"] == DISCOM["id"]
    req = c["credentialSubject"]["meterDataRequest"]
    assert req["resources"] == [METER] and req["duration"] == "P180D"
    assert req["capabilitiesRequested"]["profiles"][0]["profileType"] == "IntervalProfile"


def test_verify_rejects_expired():
    later = FROM + timedelta(days=181)
    assert "expired" in credentials.verify(vc(), METER, DAY_START, DAY_END, later)


def test_verify_rejects_window_outside_scope():
    old = FROM - timedelta(days=2)
    assert credentials.verify(vc(), METER, old, old + timedelta(days=1), NOW)


def test_verify_rejects_other_meter():
    assert credentials.verify(vc(), METER + "X", DAY_START, DAY_END, NOW)


def test_verify_rejects_missing_and_wrong_type():
    assert credentials.verify(None, METER, DAY_START, DAY_END, NOW)
    bad = vc() | {"type": ["VerifiableCredential"]}
    assert credentials.verify(bad, METER, DAY_START, DAY_END, NOW)
