from fastapi.testclient import TestClient

from mock_ies.main import app

client = TestClient(app)
DGVCL = "did:web:dgvcl.mock-discom.example"


def test_registry_lists_three_discoms():
    names = {d["name"] for d in client.get("/registry").json()}
    assert names == {"DGVCL", "APEPDCL", "PVVNL"}


def test_discover_seeded():
    r = client.post("/discover", json={"discomId": DGVCL, "consumerNumber": "MOCK-GJ-HT-0001"})
    assert r.status_code == 200
    body = r.json()
    assert body["meterSerial"] == "MOCK-MTR-GJ-0001"
    assert body["contractDemandKva"] == 1500
    assert body["offer"]["accessMethod"] == "INLINE"


def test_discover_unknown_discom_404():
    r = client.post("/discover", json={"discomId": "did:web:nope", "consumerNumber": "X"})
    assert r.status_code == 404
    assert r.json()["detail"] == "Unknown DISCOM"


def test_consent_returns_stub_vc():
    meter = f"{DGVCL}:meters:MOCK-MTR-GJ-0001"
    r = client.post("/consent", json={
        "discomId": DGVCL, "meterDid": meter, "granteeId": "peakwatch.mock-bap.example",
        "from": "2026-08-22T14:30:00Z", "durationDays": 180,
    })
    assert r.status_code == 200
    vc = r.json()
    assert vc["proof"]["proofValue"] == "STUB-NOT-SIGNED"
    assert vc["credentialSubject"]["meterDataRequest"]["resources"] == [meter]
