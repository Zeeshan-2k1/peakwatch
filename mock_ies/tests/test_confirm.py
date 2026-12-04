from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from mock_ies import clock, credentials, main, scenarios

DATASET = "https://schema.nfh.global/DatasetItem/v1.1/context.jsonld"
FIXED_NOW = datetime(2026, 11, 20, 14, 30, tzinfo=UTC)       # 20:00 IST
PAST_DAY = datetime(2026, 11, 18, 18, 30, tzinfo=UTC)        # 2026-11-19 00:00 IST
TODAY = datetime(2026, 11, 19, 18, 30, tzinfo=UTC)           # 2026-11-20 00:00 IST
DGVCL = scenarios.DISCOMS[0]
APEPDCL = scenarios.DISCOMS[1]
NORMAL_METER = scenarios.meter_did(DGVCL["id"], "MOCK-MTR-GJ-0002")
MISSING_METER = scenarios.meter_did(APEPDCL["id"], "MOCK-MTR-AP-0002")

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    sent = []
    monkeypatch.setattr(clock, "now", lambda: FIXED_NOW)
    monkeypatch.setattr(main, "post_callback", lambda url, body: sent.append((url, body)))
    monkeypatch.setattr(main.time, "sleep", lambda s: sent.append(("sleep", s)))
    main.FAULTS.update(main.DEFAULT_FAULTS)
    main.DELIVERIES.clear()
    return sent


def vc_for(meter, discom=DGVCL):
    return credentials.issue(discom, "peakwatch.mock-bap.example", meter, FIXED_NOW - timedelta(days=90), 180, FIXED_NOW)


def confirm(meter, day_start=PAST_DAY, vc="default", txn="txn-1", discom=DGVCL):
    credential = vc_for(meter, discom) if vc == "default" else vc
    body = {
        "context": {
            "networkId": "peakwatch-mock-network", "version": "2.0.0", "action": "confirm",
            "bapId": "peakwatch.mock-bap.example", "bapUri": "http://bap.test/ies",
            "bppId": discom["bppId"], "bppUri": "http://mock.test",
            "transactionId": txn, "messageId": "msg-1", "timestamp": "2026-11-20T14:30:00Z",
            "schemaContext": [DATASET],
        },
        "message": {"contract": {"commitments": [{"resources": [{
            "id": "meterdata-interval",
            "resourceAttributes": {
                "@context": DATASET, "@type": "DatasetItem", "accessMethod": "INLINE",
                "meterDataRequest": {
                    "resources": [meter], "scope": "ResourceOnly",
                    "from": day_start.isoformat().replace("+00:00", "Z"), "duration": "P1D",
                    "capabilitiesRequested": {"profiles": [{"profileType": "IntervalProfile"}]},
                },
                "credential": credential,
            },
        }]}]}},
    }
    return client.post("/confirm", json=body)


def posts(sent, suffix):
    return [b for u, b in sent if u != "sleep" and u.endswith(suffix)]


def intervals(on_status_body):
    payload = on_status_body["message"]["contract"]["commitments"][0]["resources"][0]["resourceAttributes"]["dataPayload"]
    return next(p for p in payload if p["profileType"] == "INTERVAL")["intervals"]


def test_confirm_acks_and_sends_on_confirm_then_on_status(fresh_state):
    r = confirm(NORMAL_METER)
    assert r.status_code == 200 and r.json() == {"message": {"ack": {"status": "ACK"}}}
    urls = [u for u, _ in fresh_state if u != "sleep"]
    assert urls == ["http://bap.test/ies/on_confirm", "http://bap.test/ies/on_status"]
    assert {b["context"]["transactionId"] for u, b in fresh_state if u != "sleep"} == {"txn-1"}
    on_status = posts(fresh_state, "/on_status")[0]
    assert on_status["context"]["action"] == "on_status"
    attrs = on_status["message"]["contract"]["commitments"][0]["resources"][0]["resourceAttributes"]
    assert attrs["@type"] == "DatasetItem" and attrs["accessMethod"] == "INLINE"
    assert len(intervals(on_status)) == 96


def test_today_is_partial(fresh_state):
    confirm(NORMAL_METER, day_start=TODAY)
    assert len(intervals(posts(fresh_state, "/on_status")[0])) == 80


def test_late_backfill(fresh_state):
    confirm(MISSING_METER, txn="a", discom=APEPDCL)
    confirm(MISSING_METER, txn="b", discom=APEPDCL)
    first, second = posts(fresh_state, "/on_status")
    assert len(intervals(first)) < 77
    assert len(intervals(second)) == 96


def test_duplicate_on_status_posts_twice(fresh_state):
    main.FAULTS["DUPLICATE_ON_STATUS"] = True
    confirm(NORMAL_METER)
    assert len(posts(fresh_state, "/on_status")) == 2


def test_fail_next_sends_error_once_then_clears(fresh_state):
    main.FAULTS["FAIL_NEXT"] = True
    confirm(NORMAL_METER, txn="a")
    confirm(NORMAL_METER, txn="b")
    first, second = posts(fresh_state, "/on_status")
    assert first["error"]["code"] == "DELIVERY_FAILED"
    assert "error" not in second and main.FAULTS["FAIL_NEXT"] is False


def test_bad_payload_once(fresh_state):
    main.FAULTS["BAD_PAYLOAD"] = True
    confirm(NORMAL_METER, txn="a")
    confirm(NORMAL_METER, txn="b")
    bad, good = posts(fresh_state, "/on_status")
    bad_profile = next(p for p in bad["message"]["contract"]["commitments"][0]["resources"][0]["resourceAttributes"]["dataPayload"] if p["profileType"] == "INTERVAL")
    assert bad_profile["meterRefs"][0]["value"] != NORMAL_METER
    assert any(i["id"] == 500 for i in bad_profile["intervals"])
    assert len(intervals(good)) == 96


def test_expired_consent_fault_nacks_once(fresh_state):
    main.FAULTS["EXPIRED_CONSENT"] = True
    r1 = confirm(NORMAL_METER, txn="a")
    r2 = confirm(NORMAL_METER, txn="b")
    assert r1.status_code == 400 and r1.json()["error"]["code"] == "CONSENT_INVALID"
    assert "expired" in r1.json()["error"]["message"]
    assert r2.status_code == 200
    assert len(posts(fresh_state, "/on_status")) == 1


def test_invalid_credential_nacks_400(fresh_state):
    r = confirm(NORMAL_METER, vc=None)
    assert r.status_code == 400 and r.json()["message"]["ack"]["status"] == "NACK"
    assert posts(fresh_state, "/on_status") == []


def test_delay_ms_sleeps_before_callbacks(fresh_state):
    main.FAULTS["DELAY_MS"] = 1500
    confirm(NORMAL_METER)
    assert fresh_state[0] == ("sleep", 1.5)


def test_admin_faults_roundtrip_and_rejects_unknown_key():
    assert client.post("/_admin/faults", json={"DELAY_MS": 250}).json()["DELAY_MS"] == 250
    assert client.get("/_admin/faults").json()["DELAY_MS"] == 250
    assert client.post("/_admin/faults", json={"NOPE": True}).status_code == 422
