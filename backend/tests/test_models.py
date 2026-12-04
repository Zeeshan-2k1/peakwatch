from datetime import UTC, datetime

from app.db import Base
from app.models import Organization, Site


def _unique_sets(table_name):
    table = Base.metadata.tables[table_name]
    sets = [{c.name for c in con.columns} for con in table.constraints if con.__class__.__name__ == "UniqueConstraint"]
    sets += [{c.name} for c in table.columns if c.unique]
    return sets


def test_unique_constraints_exist():
    expected = {
        "energy_transactions": [{"site_id", "profile", "window_date"}, {"ies_transaction_id"}],
        "interval_readings": [{"site_id", "ts_start"}],
        "alerts": [{"site_id", "billing_month", "level"}],
        "data_quality_reports": [{"site_id", "window_date", "exchange_id"}],
        "ies_exchanges": [{"ies_transaction_id"}],
        "sites": [{"discom_id", "consumer_number"}],
    }
    for table, wanted in expected.items():
        for cols in wanted:
            assert cols in _unique_sets(table), f"{table} missing UNIQUE{sorted(cols)}"


def test_utc_datetime_roundtrip_is_aware(session):
    org = Organization(name="Org")
    session.add(org)
    session.flush()
    created = datetime(2026, 11, 29, 9, 30, tzinfo=UTC)
    session.add(Site(
        org_id=org.id, name="S", state="Gujarat", discom_id="did:web:x", discom_name="X",
        consumer_number="C1", contract_demand_kva=100, entered_contract_kva=100, created_at=created,
    ))
    session.commit()
    session.expire_all()
    site = session.query(Site).one()
    assert site.created_at == created
    assert site.created_at.tzinfo is not None
