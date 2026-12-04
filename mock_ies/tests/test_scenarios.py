from mock_ies import scenarios

DGVCL = "did:web:dgvcl.mock-discom.example"


def test_seeded_consumer_maps_to_table_values():
    rec = scenarios.lookup_consumer(DGVCL, "MOCK-GJ-HT-0001")
    assert rec["meter_serial"] == "MOCK-MTR-GJ-0001"
    assert rec["contract_kva"] == 1500
    assert rec["scenario"] == "BREACH"
    assert rec["meter_did"] == "did:web:dgvcl.mock-discom.example:meters:MOCK-MTR-GJ-0001"


def test_auto_provision_is_deterministic():
    a = scenarios.lookup_consumer(DGVCL, "X-123")
    b = scenarios.lookup_consumer(DGVCL, "X-123")
    assert a == b
    assert a["meter_serial"].startswith("MOCK-MTR-")
    assert a["scenario"] == "NORMAL"
    assert 300 <= a["contract_kva"] <= 1700
    assert scenarios.meter_record(a["meter_serial"])["contract_kva"] == a["contract_kva"]


def test_serial_from_did():
    assert scenarios.serial_from_did(f"{DGVCL}:meters:MOCK-MTR-GJ-0001") == "MOCK-MTR-GJ-0001"


def test_discom_lookup():
    assert scenarios.discom(DGVCL)["state"] == "Gujarat"
    assert scenarios.discom("did:web:nope") is None
