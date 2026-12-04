from datetime import UTC, date, datetime

from app.models import EnergyTransaction, IesExchange, Organization, Site, SyncAttempt
from app.services.transactions import ledger_metrics, record_transaction

T0 = datetime(2026, 11, 18, 18, 30, tzinfo=UTC)


def make_site(session, name, discom):
    org = session.query(Organization).first() or Organization(name="Org")
    session.add(org)
    session.flush()
    site = Site(org_id=org.id, name=name, state="S", discom_id=f"did:web:{discom}", discom_name=discom,
                consumer_number=name, contract_demand_kva=1000, entered_contract_kva=1000)
    session.add(site)
    session.flush()
    return site


def make_exchange(session, site, txn):
    ex = IesExchange(ies_transaction_id=txn, site_id=site.id, window_start=T0, window_end=T0)
    session.add(ex)
    session.flush()
    return ex


def record(session, site, day, txn):
    ex = make_exchange(session, site, txn)
    return record_transaction(session, site_id=site.id, window_date=day, ies_transaction_id=txn,
                              exchange_id=ex.id, rows_ingested=96)


def test_record_once(session):
    site = make_site(session, "A", "DGVCL")
    assert record(session, site, date(2026, 11, 19), "t1") is True
    assert record(session, site, date(2026, 11, 19), "t2") is False   # same site-day
    ex = make_exchange(session, site, "t3")
    # same IES transaction on another day
    assert record_transaction(session, site_id=site.id, window_date=date(2026, 11, 18), ies_transaction_id="t1",
                              exchange_id=ex.id, rows_ingested=96) is False
    session.commit()
    assert session.query(EnergyTransaction).count() == 1


def test_dedup_keeps_outer_transaction(session):
    site = make_site(session, "A", "DGVCL")
    record(session, site, date(2026, 11, 19), "t1")
    session.commit()
    session.add(SyncAttempt(site_id=site.id, window_date=date(2026, 11, 19), outcome="RESYNC"))
    assert record(session, site, date(2026, 11, 19), "t2") is False
    session.commit()
    assert session.query(SyncAttempt).count() == 1
    assert session.query(EnergyTransaction).count() == 1


def test_metrics_counts(session):
    a = make_site(session, "A", "DGVCL")
    b = make_site(session, "B", "APEPDCL")
    record(session, a, date(2026, 11, 18), "t1")
    record(session, a, date(2026, 11, 19), "t2")
    record(session, b, date(2026, 11, 19), "t3")
    session.commit()
    m = ledger_metrics(session, None, None)
    assert m["total"] == 3
    assert m["per_day"] == [{"date": date(2026, 11, 18), "count": 1}, {"date": date(2026, 11, 19), "count": 2}]
    assert m["per_week"] == [{"week": "2026-W47", "count": 3}]
    assert {(r["site_name"], r["count"]) for r in m["per_site"]} == {("A", 2), ("B", 1)}
    assert {(r["discom_name"], r["count"]) for r in m["per_discom"]} == {("DGVCL", 2), ("APEPDCL", 1)}
    assert m["active_sites"] == 2 and m["per_active_site"] == 1.5
    filtered = ledger_metrics(session, date(2026, 11, 19), None)
    assert filtered["total"] == 2 and filtered["active_sites"] == 2


def test_metrics_empty(session):
    m = ledger_metrics(session, None, None)
    assert m["total"] == 0 and m["active_sites"] == 0 and m["per_active_site"] == 0.0
