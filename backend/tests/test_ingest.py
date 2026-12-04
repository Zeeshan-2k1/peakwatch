import threading
from datetime import UTC, date, datetime

import pytest
from sqlalchemy.orm import Session

from app.ies.client import IESRejected, IESUnavailable
from app.models import DataQualityReport, EnergyTransaction, IesExchange, IntervalReading, SyncAttempt
from app.services import ServiceError, sync
from app.services.demand import day_window
from app.services.linking import link_site
from tests.conftest import FakeIESClient, make_site
from tests.factories import meter_data, on_confirm_body, on_status_body

YESTERDAY = date(2026, 11, 19)   # complete at NOW
TODAY = date(2026, 11, 20)       # 80 blocks elapsed at NOW (20:00 IST)
TZ = "Asia/Kolkata"


@pytest.fixture
def site(session, at_now, fake_client):
    s = make_site(session)
    link_site(session, fake_client, s.id)
    return s


def deliver(session, site, day, kvas, client, estimated=()):
    ex = sync.start_sync(session, client, site.id, day)
    sync.handle_on_confirm(session, on_confirm_body(ex.ies_transaction_id))
    start, _ = day_window(TZ, day)
    body = on_status_body(ex.ies_transaction_id, meter_data(site.meter_did, start, kvas, set(estimated)))
    return ex, body, sync.handle_on_status(session, body)


def count(session, model):
    return session.query(model).count()


def outcomes(session):
    return [a.outcome for a in session.query(SyncAttempt).order_by(SyncAttempt.id)]


def test_one_site_day_stores_96_rows_and_counts_once(session, site, fake_client):
    ex, _, outcome = deliver(session, site, YESTERDAY, [800.0] * 96, fake_client)
    assert outcome == "COUNTED"
    assert count(session, IntervalReading) == 96
    assert count(session, EnergyTransaction) == 1
    assert count(session, DataQualityReport) == 1
    session.refresh(ex)
    assert ex.status == "DELIVERED"
    assert fake_client.confirms[0]["window_start"] == datetime(2026, 11, 18, 18, 30, tzinfo=UTC)


def test_readings_convert_block_energy_to_kva(session, site, fake_client):
    deliver(session, site, YESTERDAY, [800.0] * 96, fake_client)
    row = session.query(IntervalReading).first()
    assert row.kva_demand == pytest.approx(800.0)
    assert row.kw == pytest.approx(760.0)  # factory uses kWh = 0.95 x kVAh


def test_same_on_status_twice_counts_once(session, site, fake_client):
    _, body, first = deliver(session, site, YESTERDAY, [800.0] * 96, fake_client)
    assert (first, sync.handle_on_status(session, body)) == ("COUNTED", "DUPLICATE_CALLBACK")
    assert count(session, EnergyTransaction) == 1


def test_resync_refreshes_rows_no_new_transaction(session, site, fake_client):
    deliver(session, site, YESTERDAY, [800.0] * 96, fake_client)
    _, _, outcome = deliver(session, site, YESTERDAY, [600.0] * 96, fake_client)
    assert outcome == "RESYNC"
    assert count(session, EnergyTransaction) == 1
    assert count(session, IntervalReading) == 96
    assert all(r.kva_demand == pytest.approx(600.0) for r in session.query(IntervalReading))


def test_concurrent_duplicate_callbacks_count_once(engine, session, site, fake_client, monkeypatch):
    ex = sync.start_sync(session, fake_client, site.id, YESTERDAY)
    start, _ = day_window(TZ, YESTERDAY)
    body = on_status_body(ex.ies_transaction_id, meter_data(site.meter_did, start, [800.0] * 96))

    # Hold both threads after the "already delivered?" read, so both reach the write together.
    gate = threading.Barrier(2, timeout=10)
    original = sync.parse_interval_profile

    def parse_then_wait(*args):
        result = original(*args)
        gate.wait()
        return result

    monkeypatch.setattr(sync, "parse_interval_profile", parse_then_wait)
    results = []

    def worker():
        with Session(engine) as s:
            results.append(sync.handle_on_status(s, body))

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert sorted(results) == ["COUNTED", "DUPLICATE_CALLBACK"]
    assert count(session, EnergyTransaction) == 1


def test_failed_delivery_counts_nothing(session, site, fake_client):
    ex = sync.start_sync(session, fake_client, site.id, YESTERDAY)
    outcome = sync.handle_on_status(session, on_status_body(ex.ies_transaction_id, error=("DELIVERY_FAILED", "meter offline")))
    assert outcome == "FAILED"
    session.refresh(ex)
    assert ex.status == "FAILED" and "meter offline" in ex.error
    assert count(session, EnergyTransaction) == 0 and count(session, IntervalReading) == 0


def test_malformed_payload_validation_error(session, site, fake_client):
    ex = sync.start_sync(session, fake_client, site.id, YESTERDAY)
    start, _ = day_window(TZ, YESTERDAY)
    md = meter_data("did:web:someone-else", start, [800.0] * 96)
    assert sync.handle_on_status(session, on_status_body(ex.ies_transaction_id, md)) == "VALIDATION_ERROR"
    session.refresh(ex)
    assert ex.status == "FAILED"
    assert count(session, EnergyTransaction) == 0 and count(session, IntervalReading) == 0


def test_out_of_scope_nack_marks_failed(session, site):
    client = FakeIESClient(raise_on_confirm=IESRejected("credential expired"))
    ex = sync.start_sync(session, client, site.id, YESTERDAY)
    session.refresh(ex)
    assert ex.status == "FAILED" and ex.error == "credential expired"
    assert outcomes(session) == ["FAILED"]
    assert count(session, EnergyTransaction) == 0


def test_unreachable_provider_marks_failed_and_raises_502(session, site):
    client = FakeIESClient(raise_on_confirm=IESUnavailable("refused"))
    with pytest.raises(ServiceError) as err:
        sync.start_sync(session, client, site.id, YESTERDAY)
    assert err.value.status_code == 502 and err.value.message == "Mock IES unreachable"
    assert session.query(IesExchange).one().status == "FAILED"


def test_low_completeness_not_counted_then_complete_resync_counts_once(session, site, fake_client):
    holes = [None if 30 <= i < 56 else 800.0 for i in range(96)]  # 70 of 96 present
    assert deliver(session, site, YESTERDAY, holes, fake_client)[2] == "LOW_QUALITY_NOT_COUNTED"
    assert count(session, EnergyTransaction) == 0
    report = session.query(DataQualityReport).one()
    assert (report.valid_intervals, report.missing_intervals, report.longest_gap_intervals, report.grade) == (70, 26, 26, "POOR")
    assert session.query(IntervalReading).filter_by(validation_status="MISSING").count() == 26
    assert deliver(session, site, YESTERDAY, [800.0] * 96, fake_client)[2] == "COUNTED"
    assert deliver(session, site, YESTERDAY, [800.0] * 96, fake_client)[2] == "RESYNC"
    assert count(session, EnergyTransaction) == 1


def test_partial_today_not_counted_then_counts_after_day_end(session, site, fake_client, at_now):
    assert deliver(session, site, TODAY, [800.0] * 80, fake_client)[2] == "PARTIAL_DAY_NOT_COUNTED"
    report = session.query(DataQualityReport).one()
    assert report.expected_intervals == 80 and report.grade == "GOOD"
    assert count(session, EnergyTransaction) == 0
    at_now(datetime(2026, 11, 21, 14, 30, tzinfo=UTC))
    assert deliver(session, site, TODAY, [800.0] * 96, fake_client)[2] == "COUNTED"


def test_lone_spike_marked_suspect(session, site, fake_client):
    kvas = [700.0] * 96
    kvas[57] = 1400.0
    deliver(session, site, YESTERDAY, kvas, fake_client)
    suspect = session.query(IntervalReading).filter_by(suspect=True).all()
    assert len(suspect) == 1 and suspect[0].kva_demand == pytest.approx(1400.0)
    assert session.query(DataQualityReport).one().grade == "POOR"


def test_sync_today_before_first_block_rejected(session, site, fake_client, at_now):
    at_now(datetime(2026, 11, 19, 18, 40, tzinfo=UTC))  # 2026-11-20 00:10 IST
    with pytest.raises(ServiceError) as err:
        sync.start_sync(session, fake_client, site.id, TODAY)
    assert (err.value.status_code, err.value.message) == (400, "No complete 15-minute block yet for today")


def test_future_date_rejected(session, site, fake_client):
    with pytest.raises(ServiceError) as err:
        sync.start_sync(session, fake_client, site.id, date(2026, 11, 21))
    assert (err.value.status_code, err.value.message) == (400, "Cannot sync a future date")


def test_unlinked_site_409(session, at_now, fake_client):
    s = make_site(session, consumer="C2")
    with pytest.raises(ServiceError) as err:
        sync.start_sync(session, fake_client, s.id, YESTERDAY)
    assert (err.value.status_code, err.value.message) == (409, "Link the site first")


def test_day_outside_consent_409(session, site, fake_client):
    with pytest.raises(ServiceError) as err:
        sync.start_sync(session, fake_client, site.id, date(2026, 6, 1))
    assert err.value.status_code == 409 and "No active consent covers 2026-06-01" == err.value.message


def test_on_status_unknown_transaction_is_acked_and_ignored(session, site):
    assert sync.handle_on_status(session, on_status_body("never-sent", [])) == "UNKNOWN_TRANSACTION"
    assert count(session, SyncAttempt) == 0 and count(session, IntervalReading) == 0


def test_on_confirm_marks_confirmed(session, site, fake_client):
    ex = sync.start_sync(session, fake_client, site.id, YESTERDAY)
    sync.handle_on_confirm(session, on_confirm_body(ex.ies_transaction_id))
    session.refresh(ex)
    assert ex.status == "CONFIRMED"


def test_string_error_callback_fails_cleanly(session, site, fake_client):
    # Final review M3: a malformed provider error must fail the exchange, not raise and leave it stuck.
    ex = sync.start_sync(session, fake_client, site.id, YESTERDAY)
    body = {"context": {"action": "on_status", "transactionId": ex.ies_transaction_id}, "error": "boom"}
    assert sync.handle_on_status(session, body) == "FAILED"
    session.refresh(ex)
    assert ex.status == "FAILED" and "boom" in ex.error


def test_confirm_timeout_after_delivery_keeps_delivered(engine, session, site):
    # Final review M4: the provider delivered, then confirm timed out on our side.
    # The late failure must not overwrite a DELIVERED, counted exchange.
    class DeliversThenTimesOut(FakeIESClient):
        def confirm(self, **kw):
            start, _ = day_window(TZ, YESTERDAY)
            with Session(engine) as s:
                sync.handle_on_status(s, on_status_body(kw["transaction_id"], meter_data(kw["meter_did"], start, [800.0] * 96)))
            raise IESUnavailable("read timeout")

    ex = sync.start_sync(session, DeliversThenTimesOut(), site.id, YESTERDAY)
    session.refresh(ex)
    assert ex.status == "DELIVERED"
    assert count(session, EnergyTransaction) == 1
    assert "FAILED" not in outcomes(session)


def test_nack_response_carries_the_reason(engine, site):
    # The UI shows this 202 body straight away; it must already say why the provider refused.
    # expire_on_commit=False, exactly like app.db.SessionLocal, so stale objects are not reloaded.
    with Session(engine, expire_on_commit=False) as s:
        ex = sync.start_sync(s, FakeIESClient(raise_on_confirm=IESRejected("credential expired")), site.id, YESTERDAY)
        assert (ex.status, ex.error) == ("FAILED", "credential expired")
