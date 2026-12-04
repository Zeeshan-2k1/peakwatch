"""Current-month status and the alert lifecycle for a site.

After every ingest the billing month is recomputed from stored readings, so alerts follow the
data, including when a re-sync replaces a glitch:
- an open alert exists for the current level (created, or reopened if it was closed);
- open alerts above the current level are closed ("cleared by re-sync");
- alerts below it are left alone, so WARNING then BREACH keeps both (history).
UNIQUE(site_id, billing_month, level) makes repeated ingests idempotent.
"""
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import clock
from app.models import Alert, DataQualityReport, IntervalReading, Site
from app.services.demand import (
    billing_month_label, billing_window, business_date, level_of, peak_reading, status_for, utilisation_pct,
)

RANK = {"WARNING": 1, "BREACH": 2}


@dataclass(frozen=True)
class SiteStatus:
    billing_month: str
    max_demand_kva: float | None
    utilisation_pct: float | None
    status: str
    peak_ts: datetime | None
    peak_suspect: bool
    peak_estimated: bool
    peak_day_grade: str | None


def current_status(session: Session, site: Site, now: datetime) -> SiteStatus:
    today = business_date(site.timezone, now)
    month = billing_month_label(today)
    start, end = billing_window(site, today)
    readings = session.scalars(select(IntervalReading).where(
        IntervalReading.site_id == site.id, IntervalReading.ts_start >= start, IntervalReading.ts_start < end,
    ).order_by(IntervalReading.ts_start)).all()
    peak = peak_reading(readings)
    if peak is None:
        return SiteStatus(month, None, None, "NO_DATA", None, False, False, None)
    util = utilisation_pct(peak.kva_demand, site.contract_demand_kva)
    status = status_for(util, site.warn_pct, site.breach_pct, peak.suspect)
    if peak.suspect:
        # A glitch must not hide a real breach: if the trustworthy readings reach the same
        # level on their own, report that peak as verified instead.
        clean = peak_reading(r for r in readings if not r.suspect)
        if clean is not None:
            clean_util = utilisation_pct(clean.kva_demand, site.contract_demand_kva)
            clean_status = status_for(clean_util, site.warn_pct, site.breach_pct, False)
            if level_of(clean_status) == level_of(status):
                peak, util, status = clean, clean_util, clean_status
    peak_day = business_date(site.timezone, peak.ts_start)
    day_grade = session.scalar(
        select(DataQualityReport.grade)
        .where(DataQualityReport.site_id == site.id, DataQualityReport.window_date == peak_day)
        .order_by(DataQualityReport.id.desc()).limit(1))
    return SiteStatus(
        billing_month=month, max_demand_kva=peak.kva_demand, utilisation_pct=util,
        status=status,
        peak_ts=peak.ts_start, peak_suspect=peak.suspect,
        peak_estimated=peak.validation_status == "ESTIMATED", peak_day_grade=day_grade,
    )


def _apply(session: Session, site: Site, st: SiteStatus) -> None:
    level = level_of(st.status)
    month_alerts = session.scalars(select(Alert).where(Alert.site_id == site.id, Alert.billing_month == st.billing_month)).all()
    for alert in month_alerts:
        if alert.closed_at is None and (level is None or RANK[alert.level] > RANK[level]):
            alert.closed_at = clock.utc_now()
            alert.close_reason = "cleared by re-sync"
    if level is None:
        return
    alert = next((a for a in month_alerts if a.level == level), None)
    if alert is None:
        alert = Alert(site_id=site.id, level=level, billing_month=st.billing_month)
        session.add(alert)
    # A reopened alert, or one that just became verified, is news again: show it as open.
    if alert.closed_at is not None or (alert.verified is False and not st.peak_suspect):
        alert.acknowledged_at = None
        alert.triggered_at = clock.utc_now()
    alert.closed_at = None
    alert.close_reason = None
    alert.verified = not st.peak_suspect
    alert.low_confidence = st.peak_day_grade == "POOR"
    alert.peak_kva = st.max_demand_kva
    alert.contract_kva = site.contract_demand_kva


def refresh_alerts(session: Session, site: Site, now: datetime) -> SiteStatus:
    # Take the site's write lock BEFORE reading (a no-op update): two ingests for one site
    # then refresh one after the other, so neither can act on a stale read or insert a
    # duplicate alert. SQLite serialises on it; Postgres row-locks the site.
    session.execute(update(Site).where(Site.id == site.id).values(id=Site.id))
    st = current_status(session, site, now)
    _apply(session, site, st)
    session.commit()
    return st
