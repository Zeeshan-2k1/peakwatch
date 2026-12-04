import json
from datetime import UTC, datetime

import httpx
import pytest

from app import config
from app.ies.client import IESRejected, IESUnavailable
from app.ies.mock_client import MockIESClient

DGVCL = "did:web:dgvcl.mock-discom.example"
METER = f"{DGVCL}:meters:MOCK-MTR-GJ-0001"
START = datetime(2026, 11, 18, 18, 30, tzinfo=UTC)


def client_with(handler):
    seen = []

    def wrapped(request: httpx.Request):
        seen.append(request)
        return handler(request)

    return MockIESClient("http://mock.test", transport=httpx.MockTransport(wrapped)), seen


def test_confirm_envelope_shape():
    client, seen = client_with(lambda r: httpx.Response(200, json={"message": {"ack": {"status": "ACK"}}}))
    client.confirm(transaction_id="txn-1", discom_id=DGVCL, meter_did=METER, window_start=START, credential={"id": "vc"})
    req = seen[0]
    assert req.url.path == "/confirm"
    body = json.loads(req.content)
    ctx = body["context"]
    assert ctx["action"] == "confirm" and ctx["version"] == "2.0.0"
    assert ctx["transactionId"] == "txn-1"
    assert ctx["bapUri"] == config.BAP_URI and ctx["bapId"] == config.BAP_ID
    assert ctx["bppId"] == "dgvcl.mock-discom.example"
    attrs = body["message"]["contract"]["commitments"][0]["resources"][0]["resourceAttributes"]
    assert attrs["@type"] == "DatasetItem" and attrs["accessMethod"] == "INLINE"
    request = attrs["meterDataRequest"]
    assert request["resources"] == [METER]
    assert request["from"] == "2026-11-18T18:30:00Z" and request["duration"] == "P1D"
    assert request["capabilitiesRequested"]["profiles"][0]["profileType"] == "IntervalProfile"
    assert attrs["credential"] == {"id": "vc"}


def test_confirm_nack_raises_rejected():
    nack = {"message": {"ack": {"status": "NACK"}}, "error": {"code": "CONSENT_INVALID", "message": "credential expired"}}
    client, _ = client_with(lambda r: httpx.Response(400, json=nack))
    with pytest.raises(IESRejected, match="credential expired"):
        client.confirm(transaction_id="t", discom_id=DGVCL, meter_did=METER, window_start=START, credential={})


def test_confirm_connect_error_raises_unavailable():
    def boom(request):
        raise httpx.ConnectError("refused")

    client, _ = client_with(boom)
    with pytest.raises(IESUnavailable):
        client.confirm(transaction_id="t", discom_id=DGVCL, meter_did=METER, window_start=START, credential={})


def test_server_error_raises_unavailable():
    client, _ = client_with(lambda r: httpx.Response(500, text="oops"))
    with pytest.raises(IESUnavailable):
        client.list_discoms()


def test_list_discoms_and_discover():
    def handler(r):
        if r.url.path == "/registry":
            return httpx.Response(200, json=[{"id": DGVCL, "name": "DGVCL", "state": "Gujarat", "bppId": "x"}])
        return httpx.Response(200, json={"meterSerial": "S1", "meterDid": METER, "contractDemandKva": 1500})

    client, seen = client_with(handler)
    assert client.list_discoms()[0].state == "Gujarat"
    found = client.discover(DGVCL, "MOCK-GJ-HT-0001")
    assert (found.meter_serial, found.meter_did, found.contract_demand_kva) == ("S1", METER, 1500)
    assert json.loads(seen[1].content) == {"discomId": DGVCL, "consumerNumber": "MOCK-GJ-HT-0001"}


def test_discover_unknown_discom_rejected():
    client, _ = client_with(lambda r: httpx.Response(404, json={"detail": "Unknown DISCOM"}))
    with pytest.raises(IESRejected, match="Unknown DISCOM"):
        client.discover("did:web:nope", "X")


def test_request_consent_body():
    client, seen = client_with(lambda r: httpx.Response(200, json={"id": "vc"}))
    assert client.request_consent(DGVCL, METER, START, 180) == {"id": "vc"}
    assert json.loads(seen[0].content) == {
        "discomId": DGVCL, "meterDid": METER, "granteeId": config.BAP_ID,
        "from": "2026-11-18T18:30:00Z", "durationDays": 180}


def test_non_json_reply_raises_unavailable():
    # Final review M3: a garbled 2xx must not escape as a raw exception and strand the exchange.
    client, _ = client_with(lambda r: httpx.Response(200, text="<html>proxy page</html>"))
    with pytest.raises(IESUnavailable):
        client.confirm(transaction_id="t", discom_id=DGVCL, meter_did=METER, window_start=START, credential={})
