from datetime import UTC, datetime, timedelta

import pytest

from app.ies import consent, payloads
from tests.factories import meter_data, on_status_body, stub_vc

METER = "did:web:dgvcl.mock-discom.example:meters:MOCK-MTR-GJ-0001"
START = datetime(2026, 11, 18, 18, 30, tzinfo=UTC)  # 2026-11-19 00:00 IST


def parse(md, meter=METER, start=START):
    return payloads.parse_interval_profile(md, meter, start)


def interval_profile(md):
    return md[1]


def test_parse_96_intervals_to_readings():
    rows = parse(meter_data(METER, START, [800.0] * 96))
    assert len(rows) == 96
    assert rows[4].ts_start == START + timedelta(minutes=60)
    assert rows[4].kvah * 4 == 800.0
    assert rows[4].validation_status == "OK" and rows[4].provider_suspect is False


def test_ist_offset_start_matches_utc_window():
    md = meter_data(METER, START.astimezone(payloads.IST), [800.0] * 4)
    assert len(parse(md)) == 4


def test_absent_id_not_returned():
    kvas = [800.0] * 96
    kvas[5] = None
    assert 5 not in parse(meter_data(METER, START, kvas))


def test_estimated_override():
    assert parse(meter_data(METER, START, [800.0] * 96, estimated={7}))[7].validation_status == "ESTIMATED"


def test_rejected_maps_missing():
    md = meter_data(METER, START, [800.0] * 3)
    interval_profile(md)["intervals"][1]["overrides"] = [{"descriptorIndex": 1, "validationStatus": "REJECTED"}]
    row = parse(md)[1]
    assert row.validation_status == "MISSING" and row.kvah is None and row.kwh is None


def test_provider_suspect_flag():
    md = meter_data(METER, START, [800.0] * 3)
    interval_profile(md)["intervals"][2]["overrides"] = [{"descriptorIndex": 1, "validationStatus": "SUSPECT"}]
    row = parse(md)[2]
    assert row.validation_status == "OK" and row.provider_suspect is True


@pytest.mark.parametrize("mutate", [
    lambda p: p.update(meterRefs=[{"scheme": "DID", "value": "did:web:other"}]),           # wrong meter
    lambda p: p["intervalPeriod"].update(start="2026-11-20T00:00:00+05:30"),              # window mismatch
    lambda p: p["intervalPeriod"].update(duration="PT30M"),                                # cadence
    lambda p: p["intervals"].append({"id": 500, "payloads": [1.0, 1.0]}),                  # id out of day
    lambda p: p["intervals"].append({"id": 0, "payloads": [1.0, 1.0]}),                    # duplicate id
    lambda p: p["intervals"][0].update(payloads=["abc", 1.0]),                             # non-numeric
    lambda p: p["intervals"][0].update(payloads=[1.0, -5.0]),                              # negative energy
    lambda p: p.update(compactSequenceRef="Nope"),                                         # unknown sequence
    lambda p: p.update(profileType="DAILY"),                                               # no INTERVAL profile
])
def test_bad_payloads_raise(mutate):
    md = meter_data(METER, START, [800.0] * 4)
    mutate(interval_profile(md))
    with pytest.raises(payloads.PayloadError):
        parse(md)


def test_missing_kvah_descriptor_raises():
    md = meter_data(METER, START, [800.0] * 4)
    md[0]["payloadDescriptorSets"][0]["compactSequences"][0]["sequenceItems"].pop()
    with pytest.raises(payloads.PayloadError):
        parse(md)


def test_not_a_list_raises():
    with pytest.raises(payloads.PayloadError):
        parse(None)


def test_parse_on_status_delivered():
    cb = payloads.parse_on_status(on_status_body("t1", [{"x": 1}]))
    assert (cb.transaction_id, cb.error, cb.data_payload) == ("t1", None, [{"x": 1}])


def test_parse_on_status_error():
    cb = payloads.parse_on_status(on_status_body("t1", error=("DELIVERY_FAILED", "meter offline")))
    assert cb.error == "DELIVERY_FAILED: meter offline" and cb.data_payload is None


def test_parse_on_status_without_txn_raises():
    with pytest.raises(payloads.PayloadError):
        payloads.parse_on_status({"context": {}})


def test_parse_on_confirm():
    assert payloads.parse_on_confirm({"context": {"transactionId": "t9"}}) == "t9"


def test_read_terms():
    data_from = datetime(2026, 8, 22, tzinfo=UTC)
    terms = consent.read_terms(stub_vc(METER, data_from, 180))
    assert terms.credential_ref == "urn:uuid:test-vc"
    assert terms.issued_by == "did:web:dgvcl.mock-discom.example"
    assert terms.valid_from == data_from and terms.valid_until == data_from + timedelta(days=180)
    assert terms.scope_profile == "INTERVAL"


def test_read_terms_caps_at_credential_expiry():
    data_from = datetime(2026, 8, 22, tzinfo=UTC)
    early = data_from + timedelta(days=10)
    assert consent.read_terms(stub_vc(METER, data_from, 180, valid_until=early)).valid_until == early


def test_read_terms_malformed_raises():
    with pytest.raises(payloads.PayloadError):
        consent.read_terms({"id": "x"})


def test_infinite_value_raises():
    # Final review M3: NaN/Infinity must never be stored or counted.
    md = meter_data(METER, START, [800.0] * 4)
    interval_profile(md)["intervals"][0]["payloads"] = [1.0, float("inf")]
    with pytest.raises(payloads.PayloadError):
        parse(md)


def test_scaled_register_raises():
    # Final review M3: a multiplier other than 1 would silently mis-scale kVA; refuse it.
    md = meter_data(METER, START, [800.0] * 4)
    md[0]["payloadDescriptorSets"][0]["payloadDescriptors"][1]["multiplier"] = 1000
    with pytest.raises(payloads.PayloadError):
        parse(md)


def test_string_error_is_parsed():
    cb = payloads.parse_on_status({"context": {"transactionId": "t1"}, "error": "boom"})
    assert cb.error == "boom" and cb.data_payload is None
