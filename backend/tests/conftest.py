"""Shared pytest fixtures: a throwaway SQLite file per test, so tests never touch peakwatch.db."""
import pytest
from sqlalchemy.orm import Session

from app.db import Base, make_engine


@pytest.fixture
def engine(tmp_path):
    # A file (not :memory:) so several threads can share it in the concurrency test.
    eng = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine):
    with Session(engine) as s:
        yield s


# --- IES fake and shared helpers for service/API tests ---------------------------------------

from datetime import UTC, datetime  # noqa: E402

from app import clock  # noqa: E402
from app.ies.client import Discom, Discovery  # noqa: E402
from app.models import Organization, Site  # noqa: E402
from tests.factories import stub_vc  # noqa: E402

NOW = datetime(2026, 11, 20, 14, 30, tzinfo=UTC)  # 2026-11-20 20:00 IST
DISCOMS = [
    Discom("did:web:dgvcl.mock-discom.example", "DGVCL", "Gujarat"),
    Discom("did:web:apepdcl.mock-discom.example", "APEPDCL", "Andhra Pradesh"),
    Discom("did:web:pvvnl.mock-discom.example", "PVVNL", "Uttar Pradesh"),
]


class FakeIESClient:
    """Stands in for the provider network; records what the backend asked for."""

    def __init__(self, contract_kva=1000.0, raise_on_confirm=None, raise_on_discover=None):
        self.contract_kva = contract_kva
        self.raise_on_confirm = raise_on_confirm
        self.raise_on_discover = raise_on_discover
        self.confirms: list[dict] = []
        self.discover_calls = 0

    def list_discoms(self):
        return DISCOMS

    def discover(self, discom_id, consumer_number):
        if self.raise_on_discover:
            raise self.raise_on_discover
        self.discover_calls += 1
        serial = f"MOCK-MTR-{consumer_number}"
        return Discovery(serial, f"{discom_id}:meters:{serial}", self.contract_kva)

    def request_consent(self, discom_id, meter_did, data_from, duration_days):
        return stub_vc(meter_did, data_from, duration_days)

    def confirm(self, **kwargs):
        if self.raise_on_confirm:
            raise self.raise_on_confirm
        self.confirms.append(kwargs)


@pytest.fixture
def fake_client():
    return FakeIESClient()


@pytest.fixture
def at_now(monkeypatch):
    """Pin business time to NOW; returns a setter to move it."""
    def move(instant):
        monkeypatch.setattr(clock, "now", lambda: instant)
    move(NOW)
    return move


def make_site(session, consumer="C1", contract=1000.0, discom=DISCOMS[0]):
    org = session.query(Organization).first()
    if org is None:
        org = Organization(name="Org")
        session.add(org)
        session.flush()
    site = Site(org_id=org.id, name=f"Site {consumer}", state=discom.state, discom_id=discom.id,
                discom_name=discom.name, consumer_number=consumer,
                contract_demand_kva=contract, entered_contract_kva=contract)
    session.add(site)
    session.commit()
    return site
