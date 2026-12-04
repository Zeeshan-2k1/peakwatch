"""Per-site data endpoints: interval readings for the chart, the month summary, quality reports."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import clock
from app.db import get_session
from app.models import DataQualityReport, IntervalReading, Site
from app.routes.sites import site_or_404, summary_out
from app.schemas import DemandOut, QualityOut, ReadingOut, SummaryOut
from app.services.demand import business_date, day_window

router = APIRouter(prefix="/api/sites", tags=["demand"])
MAX_RANGE_DAYS = 62  # about two billing months; keeps one chart request small


def date_range(site: Site, date_from: date | None, date_to: date | None) -> tuple[date, date]:
    """Default to today (site timezone). Reject reversed or oversized ranges with a clear message."""
    today = business_date(site.timezone, clock.now())
    start, end = date_from or date_to or today, date_to or date_from or today
    if start > end:
        raise HTTPException(422, "'from' must not be after 'to'")
    if end - start > timedelta(days=MAX_RANGE_DAYS):
        raise HTTPException(422, f"Range too long; at most {MAX_RANGE_DAYS} days")
    return start, end


@router.get("/{site_id}/demand", response_model=DemandOut)
def demand(site_id: int, date_from: date | None = Query(None, alias="from"), date_to: date | None = Query(None, alias="to"),
           session: Session = Depends(get_session)):
    site = site_or_404(session, site_id)
    start, end = date_range(site, date_from, date_to)
    lo, hi = day_window(site.timezone, start)[0], day_window(site.timezone, end)[1]
    rows = session.scalars(select(IntervalReading).where(
        IntervalReading.site_id == site.id, IntervalReading.ts_start >= lo, IntervalReading.ts_start < hi,
    ).order_by(IntervalReading.ts_start))
    contract = site.contract_demand_kva
    return DemandOut(
        site_id=site.id, contract_kva=contract,
        warn_kva=contract * site.warn_pct / 100, breach_kva=contract * site.breach_pct / 100,
        readings=[ReadingOut(ts_start=r.ts_start, kva_demand=r.kva_demand, kw=r.kw, kwh=r.kwh,
                             validation_status=r.validation_status, suspect=r.suspect) for r in rows],
    )


@router.get("/{site_id}/summary", response_model=SummaryOut)
def summary(site_id: int, session: Session = Depends(get_session)):
    return summary_out(session, site_or_404(session, site_id))


@router.get("/{site_id}/quality", response_model=list[QualityOut])
def quality(site_id: int, date_from: date | None = Query(None, alias="from"), date_to: date | None = Query(None, alias="to"),
            session: Session = Depends(get_session)):
    site = site_or_404(session, site_id)
    start, end = date_range(site, date_from, date_to)
    rows = session.scalars(select(DataQualityReport).where(
        DataQualityReport.site_id == site.id, DataQualityReport.window_date >= start, DataQualityReport.window_date <= end,
    ).order_by(DataQualityReport.window_date, DataQualityReport.id))
    return [QualityOut.model_validate(r, from_attributes=True) for r in rows]
