from datetime import timedelta

from app.models import Consent
from app.services.linking import active_consent, link_site
from tests.conftest import NOW, FakeIESClient, make_site


def test_link_sets_meter_contract_and_consent(session, at_now):
    site = make_site(session, contract=1000)
    site, consent, changed = link_site(session, FakeIESClient(contract_kva=1200), site.id)
    assert site.meter_did.endswith(":meters:MOCK-MTR-C1")
    assert site.contract_demand_kva == 1200 and site.entered_contract_kva == 1000
    assert changed is True
    assert consent.status == "ACTIVE" and consent.credential_ref == "urn:uuid:test-vc"
    assert consent.valid_from == NOW - timedelta(days=90) and consent.valid_until == NOW + timedelta(days=90)


def test_link_is_idempotent(session, at_now, fake_client):
    site = make_site(session)
    _, first, changed = link_site(session, fake_client, site.id)
    _, second, _ = link_site(session, fake_client, site.id)
    assert first.id == second.id and changed is False
    assert session.query(Consent).count() == 1
    assert fake_client.discover_calls == 1


def test_active_consent_expires(session, at_now, fake_client):
    site = make_site(session)
    _, consent, _ = link_site(session, fake_client, site.id)
    later = consent.valid_until + timedelta(seconds=1)
    assert active_consent(session, site.id, NOW, NOW, later) is None
    session.commit()
    session.refresh(consent)
    assert consent.status == "EXPIRED"


def test_active_consent_window_must_be_inside_scope(session, at_now, fake_client):
    site = make_site(session)
    _, consent, _ = link_site(session, fake_client, site.id)
    too_old = consent.valid_from - timedelta(days=1)
    assert active_consent(session, site.id, too_old, too_old + timedelta(days=1), NOW) is None
