"""Link a site: find its meter at the DISCOM (mock discover) and obtain a consent credential.

The DISCOM's record of contract demand replaces what the user typed (the DISCOM is the
source of truth); entered_contract_kva keeps the typed value so the UI can show the difference.
"""
import json
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import clock, config
from app.ies.client import IESClient, IESRejected, IESUnavailable
from app.ies.consent import read_terms
from app.ies.payloads import PayloadError
from app.models import Consent, ConsentStatus, Site
from app.services import ServiceError


def active_consent(session: Session, site_id: int, start: datetime, end: datetime, now: datetime) -> Consent | None:
    """An ACTIVE consent whose data scope covers [start, end). Expired ones are marked EXPIRED
    (the caller commits)."""
    covering = None
    for consent in session.scalars(select(Consent).where(Consent.site_id == site_id, Consent.status == ConsentStatus.ACTIVE)):
        if consent.valid_until <= now:
            consent.status = ConsentStatus.EXPIRED
        elif covering is None and consent.valid_from <= start and end <= consent.valid_until:
            covering = consent
    return covering


def has_active_consent(session: Session, site_id: int, now: datetime) -> bool:
    """Read-only: is there an ACTIVE consent covering this moment? (Expiry is only marked when syncing.)"""
    return session.scalar(select(Consent.id).where(
        Consent.site_id == site_id, Consent.status == ConsentStatus.ACTIVE,
        Consent.valid_from <= now, Consent.valid_until > now,
    ).limit(1)) is not None


def link_site(session: Session, client: IESClient, site_id: int) -> tuple[Site, Consent, bool]:
    """Returns (site, consent, contract_changed). Linking twice reuses the active consent."""
    site = session.get(Site, site_id)
    if site is None:
        raise ServiceError(404, "Site not found")
    now = clock.now()
    existing = active_consent(session, site.id, now, now, now)
    if existing and site.meter_did:
        session.commit()
        return site, existing, site.entered_contract_kva != site.contract_demand_kva

    window = timedelta(days=config.CONSENT_WINDOW_DAYS)
    try:
        found = client.discover(site.discom_id, site.consumer_number)
        vc = client.request_consent(site.discom_id, found.meter_did, now - window, 2 * config.CONSENT_WINDOW_DAYS)
        terms = read_terms(vc)
    except IESRejected as exc:
        raise ServiceError(422, f"DISCOM refused: {exc}") from exc
    except IESUnavailable as exc:
        raise ServiceError(502, "Mock IES unreachable") from exc
    except PayloadError as exc:
        raise ServiceError(502, f"DISCOM sent an invalid consent credential: {exc}") from exc

    site.meter_serial = found.meter_serial
    site.meter_did = found.meter_did
    site.contract_demand_kva = found.contract_demand_kva
    consent = Consent(
        site_id=site.id, credential_ref=terms.credential_ref, credential_json=json.dumps(vc),
        scope_profile=terms.scope_profile, valid_from=terms.valid_from, valid_until=terms.valid_until,
        status=ConsentStatus.ACTIVE, issued_by=terms.issued_by,
    )
    session.add(consent)
    session.commit()
    return site, consent, site.entered_contract_kva != site.contract_demand_kva
