from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db import get_session
from app.ies.client import IESUnavailable
from app.main import app
from app.routes.sites import get_ies_client
from app.services.demand import day_window
from tests.conftest import DISCOMS, FakeIESClient
from tests.factories import meter_data, on_confirm_body, on_status_body

DGVCL = DISCOMS[0].id
YESTERDAY = date(2026, 11, 19)


@pytest.fixture
def api(engine, at_now):
    holder = {"client": FakeIESClient()}

    def session_override():
        with Session(engine, expire_on_commit=False) as s:
            yield s

    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[get_ies_client] = lambda: holder["client"]
    http = TestClient(app)  # no `with`: skip lifespan, so the real DB file is never created
    http.ies = holder
    http.move_clock = at_now
    yield http
    app.dependency_overrides.clear()


def create_site(api, consumer="C9", **extra):
    body = {"name": "Plant", "discom_id": DGVCL, "consumer_number": consumer, "contract_demand_kva": 1000} | extra
    return api.post("/api/sites", json=body)


def linked_site(api, consumer="C9"):
    site_id = create_site(api, consumer).json()["id"]
    return api.post(f"/api/sites/{site_id}/link").json()


def deliver(api, site, day, kvas):
    ex = api.post(f"/api/sites/{site['id']}/sync", params={"date": day.isoformat()}).json()
    api.post("/ies/on_confirm", json=on_confirm_body(ex["ies_transaction_id"]))
    start, _ = day_window("Asia/Kolkata", day)
    body = on_status_body(ex["ies_transaction_id"], meter_data(site["meter_did"], start, kvas))
    return api.post("/ies/on_status", json=body)


def test_health(api):
    assert api.get("/health").json() == {"status": "ok", "service": "backend"}


def test_discoms(api):
    assert [d["name"] for d in api.get("/api/discoms").json()] == ["DGVCL", "APEPDCL", "PVVNL"]


def test_create_list_link_sync_flow(api):
    created = create_site(api)
    assert created.status_code == 201
    body = created.json()
    assert body["state"] == "Gujarat" and body["discom_name"] == "DGVCL" and body["linked"] is False
    assert body["summary"]["status"] == "NO_DATA"

    link = api.post(f"/api/sites/{body['id']}/link").json()
    assert link["contract_changed"] is False and link["consent"]["status"] == "ACTIVE"
    site = link["site"]
    assert site["linked"] is True

    sync = api.post(f"/api/sites/{site['id']}/sync", params={"date": "2026-11-19"})
    assert sync.status_code == 202 and sync.json()["status"] == "REQUESTED"
    assert sync.json()["window_date"] == "2026-11-19"
    ack = api.post("/ies/on_status", json=on_status_body(
        sync.json()["ies_transaction_id"],
        meter_data(site["meter_did"], day_window("Asia/Kolkata", YESTERDAY)[0], [800.0] * 96)))
    assert ack.json() == {"message": {"ack": {"status": "ACK"}}}

    listed = api.get("/api/sites").json()[0]
    assert listed["summary"]["status"] == "OK"
    assert listed["summary"]["max_demand_kva"] == pytest.approx(800.0)
    assert listed["summary"]["latest_quality_grade"] == "GOOD"
    assert listed["summary"]["last_synced_at"] is not None
    assert api.get(f"/api/sites/{site['id']}/summary").json()["utilisation_pct"] == pytest.approx(80.0)
    assert api.get("/api/ledger/metrics").json()["total"] == 1
    assert api.get(f"/api/sites/{site['id']}/exchanges").json()[0]["status"] == "DELIVERED"


def test_contract_from_discom_record(api):
    api.ies["client"] = FakeIESClient(contract_kva=1200)
    link = linked_site(api)
    assert link["contract_changed"] is True and link["entered_contract_kva"] == 1000
    assert link["site"]["contract_demand_kva"] == 1200


def test_create_site_rejects_bad_input(api):
    assert create_site(api).status_code == 201
    dup = create_site(api)
    assert dup.status_code == 409
    assert dup.json()["detail"] == "Site with this consumer number already exists for this DISCOM"
    assert create_site(api, "C10", warn_pct=100, breach_pct=100).status_code == 422
    assert create_site(api, "C11", contract_demand_kva=0).status_code == 422
    unknown = create_site(api, "C12", discom_id="did:web:nope")
    assert unknown.status_code == 422 and unknown.json()["detail"] == "Unknown DISCOM"
    assert create_site(api, "   ").status_code == 422


def test_sync_when_bpp_unreachable_marks_failed(api):
    site = linked_site(api)["site"]
    api.ies["client"] = FakeIESClient(raise_on_confirm=IESUnavailable("refused"))
    r = api.post(f"/api/sites/{site['id']}/sync", params={"date": "2026-11-19"})
    assert r.status_code == 502 and r.json()["detail"] == "Mock IES unreachable"
    assert api.get(f"/api/sites/{site['id']}/exchanges").json()[0]["status"] == "FAILED"


def test_link_when_bpp_unreachable_502(api):
    site_id = create_site(api).json()["id"]
    api.ies["client"] = FakeIESClient(raise_on_discover=IESUnavailable("refused"))
    r = api.post(f"/api/sites/{site_id}/link")
    assert r.status_code == 502 and r.json()["detail"] == "Mock IES unreachable"


def test_sync_errors_map_to_http(api):
    site = linked_site(api)["site"]
    assert api.post(f"/api/sites/{site['id']}/sync", params={"date": "2026-11-25"}).status_code == 400
    assert api.post("/api/sites/999/sync", params={"date": "2026-11-19"}).status_code == 404
    assert api.post("/api/sites/999/link").status_code == 404


def test_demand_range_validation(api):
    site = linked_site(api)["site"]
    deliver(api, site, YESTERDAY, [800.0] * 96)
    sid = site["id"]
    assert api.get(f"/api/sites/{sid}/demand", params={"from": "2026-11-19", "to": "2026-11-18"}).status_code == 422
    assert api.get(f"/api/sites/{sid}/demand", params={"from": "2026-09-01", "to": "2026-11-19"}).status_code == 422
    body = api.get(f"/api/sites/{sid}/demand", params={"from": "2026-11-19", "to": "2026-11-19"}).json()
    assert len(body["readings"]) == 96 and body["contract_kva"] == 1000 and body["warn_kva"] == 900
    assert api.get(f"/api/sites/{sid}/demand").json()["readings"] == []  # default: today, not synced
    assert api.get("/api/sites/999/demand").status_code == 404


def test_quality_endpoint(api):
    site = linked_site(api)["site"]
    deliver(api, site, YESTERDAY, [800.0] * 96)
    reports = api.get(f"/api/sites/{site['id']}/quality", params={"from": "2026-11-19", "to": "2026-11-19"}).json()
    assert len(reports) == 1 and reports[0]["grade"] == "GOOD" and reports[0]["expected_intervals"] == 96


def test_alert_ack_idempotent(api):
    site = linked_site(api)["site"]
    kvas = [800.0] * 96
    kvas[40:44] = [1020.0, 1080.0, 1100.0, 1050.0]
    deliver(api, site, YESTERDAY, kvas)
    open_alerts = api.get("/api/alerts").json()
    assert len(open_alerts) == 1 and open_alerts[0]["level"] == "BREACH" and open_alerts[0]["site_name"] == "Plant"
    first = api.post(f"/api/alerts/{open_alerts[0]['id']}/ack").json()
    second = api.post(f"/api/alerts/{open_alerts[0]['id']}/ack").json()
    assert first["acknowledged_at"] is not None and first["acknowledged_at"] == second["acknowledged_at"]
    assert api.get("/api/alerts").json() == []
    assert len(api.get("/api/alerts", params={"state": "acknowledged"}).json()) == 1
    assert len(api.get("/api/alerts", params={"state": "all"}).json()) == 1
    assert api.post("/api/alerts/999/ack").status_code == 404


def test_callbacks_always_ack(api):
    ack = {"message": {"ack": {"status": "ACK"}}}
    assert api.post("/ies/on_status", json=on_status_body("never-sent", [])).json() == ack
    assert api.post("/ies/on_status", json={"no": "context"}).json() == ack
    assert api.post("/ies/on_confirm", json={"no": "context"}).json() == ack


def test_ledger_endpoints(api):
    site = linked_site(api)["site"]
    deliver(api, site, YESTERDAY, [800.0] * 96)
    deliver(api, site, YESTERDAY, [800.0] * 96)  # resync: not counted
    page = api.get("/api/ledger/transactions").json()
    assert page["total"] == 1 and page["items"][0]["window_date"] == "2026-11-19"
    assert page["items"][0]["site_name"] == "Plant"
    assert [a["outcome"] for a in api.get("/api/ledger/attempts").json()["items"]] == ["RESYNC", "COUNTED"]
    assert api.get("/api/ledger/transactions", params={"page_size": 500}).status_code == 422


def test_clock_endpoint_reports_business_time(api):
    body = api.get("/api/clock").json()
    assert body["now"].startswith("2026-11-20T14:30") and body["today"] == "2026-11-20"
    assert body["billing_month"] == "2026-11" and body["simulated"] is False and body["seconds_per_block"] is None


def test_attempts_are_paginated_newest_first(api):
    site = linked_site(api)["site"]
    for day in ("2026-11-17", "2026-11-18", "2026-11-19"):
        deliver(api, site, date.fromisoformat(day), [800.0] * 96)
    first = api.get("/api/ledger/attempts", params={"page": 1, "page_size": 2}).json()
    assert (first["total"], first["page"], first["page_size"]) == (3, 1, 2)
    assert [a["window_date"] for a in first["items"]] == ["2026-11-19", "2026-11-18"]
    second = api.get("/api/ledger/attempts", params={"page": 2, "page_size": 2}).json()
    assert [a["window_date"] for a in second["items"]] == ["2026-11-17"]
    assert api.get("/api/ledger/attempts", params={"page_size": 500}).status_code == 422
    assert api.get("/api/ledger/attempts", params={"page": 0}).status_code == 422


def test_expired_consent_is_reported_and_renew_restores_sync(api):
    from datetime import timedelta
    from tests.conftest import NOW
    site = linked_site(api)["site"]
    assert api.get("/api/sites").json()[0]["consent_active"] is True
    api.move_clock(NOW + timedelta(days=91))  # the 90-day consent window has passed
    assert api.get("/api/sites").json()[0]["consent_active"] is False
    blocked = api.post(f"/api/sites/{site['id']}/sync", params={"date": "2027-02-18"})
    assert blocked.status_code == 409 and blocked.json()["detail"] == "Consent expired: press Renew consent"
    renewed = api.post(f"/api/sites/{site['id']}/link").json()
    assert renewed["consent"]["status"] == "ACTIVE" and renewed["site"]["consent_active"] is True
    assert api.post(f"/api/sites/{site['id']}/sync", params={"date": "2027-02-18"}).status_code == 202
