"""Site endpoints: list and create sites, link one (mock discover + consent), start a site-day sync."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import clock
from app.db import get_session
from app.ies import default_client
from app.ies.client import IESClient
from app.models import Alert, DataQualityReport, ExchangeStatus, IesExchange, Organization, Site
from app.schemas import ConsentOut, DiscomOut, ExchangeOut, LinkOut, SiteCreate, SiteOut, SummaryOut
from app.services.alerts import current_status
from app.services.demand import business_date
from app.services.linking import has_active_consent, link_site
from app.services.sync import start_sync

router = APIRouter(prefix="/api", tags=["sites"])


def get_ies_client() -> IESClient:
    return default_client()


def demo_org_id(session: Session) -> int:
    """Single-tenant prototype: every site belongs to the one (seeded) organisation."""
    org = session.scalar(select(Organization).order_by(Organization.id).limit(1))
    if org is None:
        org = Organization(name="Demo Manufacturing Co. (fictional)")
        session.add(org)
        session.flush()
    return org.id


def site_or_404(session: Session, site_id: int) -> Site:
    site = session.get(Site, site_id)
    if site is None:
        raise HTTPException(404, "Site not found")
    return site


def summary_out(session: Session, site: Site) -> SummaryOut:
    st = current_status(session, site, clock.now())
    latest_grade = session.scalar(select(DataQualityReport.grade).where(DataQualityReport.site_id == site.id)
                                  .order_by(DataQualityReport.id.desc()).limit(1))
    last_synced = session.scalar(select(func.max(IesExchange.updated_at)).where(
        IesExchange.site_id == site.id, IesExchange.status == ExchangeStatus.DELIVERED))
    open_alerts = session.scalar(select(func.count()).select_from(Alert).where(
        Alert.site_id == site.id, Alert.closed_at.is_(None), Alert.acknowledged_at.is_(None)))
    return SummaryOut(
        billing_month=st.billing_month, max_demand_kva=st.max_demand_kva, utilisation_pct=st.utilisation_pct,
        status=st.status, peak_ts=st.peak_ts, peak_suspect=st.peak_suspect, peak_estimated=st.peak_estimated,
        latest_quality_grade=latest_grade, last_synced_at=last_synced, open_alerts=open_alerts,
    )


def site_out(session: Session, site: Site) -> SiteOut:
    return SiteOut(
        id=site.id, name=site.name, state=site.state, discom_id=site.discom_id, discom_name=site.discom_name,
        consumer_number=site.consumer_number, meter_serial=site.meter_serial, meter_did=site.meter_did,
        contract_demand_kva=site.contract_demand_kva, entered_contract_kva=site.entered_contract_kva,
        warn_pct=site.warn_pct, breach_pct=site.breach_pct, linked=site.meter_did is not None,
        consent_active=has_active_consent(session, site.id, clock.now()),
        summary=summary_out(session, site),
    )


def exchange_out(ex: IesExchange, site: Site) -> ExchangeOut:
    return ExchangeOut(
        id=ex.id, ies_transaction_id=ex.ies_transaction_id, window_date=business_date(site.timezone, ex.window_start),
        status=ex.status, error=ex.error, requested_at=ex.requested_at, updated_at=ex.updated_at,
    )


@router.get("/discoms", response_model=list[DiscomOut])
def list_discoms(client: IESClient = Depends(get_ies_client)):
    return [DiscomOut(id=d.id, name=d.name, state=d.state) for d in client.list_discoms()]


@router.get("/sites", response_model=list[SiteOut])
def list_sites(session: Session = Depends(get_session)):
    return [site_out(session, s) for s in session.scalars(select(Site).order_by(Site.id))]


@router.post("/sites", response_model=SiteOut, status_code=201)
def create_site(body: SiteCreate, session: Session = Depends(get_session), client: IESClient = Depends(get_ies_client)):
    discom = next((d for d in client.list_discoms() if d.id == body.discom_id), None)
    if discom is None:
        raise HTTPException(422, "Unknown DISCOM")
    duplicate = HTTPException(409, "Site with this consumer number already exists for this DISCOM")
    if session.scalar(select(Site).where(Site.discom_id == body.discom_id, Site.consumer_number == body.consumer_number)):
        raise duplicate
    site = Site(
        org_id=demo_org_id(session), name=body.name, state=discom.state, discom_id=discom.id, discom_name=discom.name,
        consumer_number=body.consumer_number, contract_demand_kva=body.contract_demand_kva,
        entered_contract_kva=body.contract_demand_kva, warn_pct=body.warn_pct, breach_pct=body.breach_pct,
    )
    session.add(site)
    try:
        session.commit()
    except IntegrityError:  # two identical requests at once: the UNIQUE constraint decides
        session.rollback()
        raise duplicate from None
    return site_out(session, site)


@router.post("/sites/{site_id}/link", response_model=LinkOut)
def link(site_id: int, session: Session = Depends(get_session), client: IESClient = Depends(get_ies_client)):
    site, consent, changed = link_site(session, client, site_id)
    return LinkOut(
        site=site_out(session, site), contract_changed=changed, entered_contract_kva=site.entered_contract_kva,
        consent=ConsentOut(id=consent.id, credential_ref=consent.credential_ref, valid_from=consent.valid_from,
                           valid_until=consent.valid_until, status=consent.status, issued_by=consent.issued_by),
    )


@router.post("/sites/{site_id}/sync", response_model=ExchangeOut, status_code=202)
def sync(site_id: int, day: date = Query(alias="date"), session: Session = Depends(get_session),
         client: IESClient = Depends(get_ies_client)):
    exchange = start_sync(session, client, site_id, day)
    return exchange_out(exchange, site_or_404(session, site_id))


@router.get("/sites/{site_id}/exchanges", response_model=list[ExchangeOut])
def exchanges(site_id: int, session: Session = Depends(get_session)):
    site = site_or_404(session, site_id)
    rows = session.scalars(select(IesExchange).where(IesExchange.site_id == site_id)
                           .order_by(IesExchange.id.desc()).limit(50))
    return [exchange_out(ex, site) for ex in rows]
