"""Optional background sync: every N minutes, sync yesterday and today for every linked site.

Off by default (config.SCHEDULER_ENABLED) so the demo stays deterministic; "Sync now" in the UI
does the same thing on demand. Turning it on is what makes "warn before the bill" unattended.
"""
import asyncio
import logging
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import clock, config
from app.db import SessionLocal
from app.ies import default_client
from app.ies.client import IESClient
from app.models import Consent, ConsentStatus, Site
from app.services import ServiceError
from app.services.demand import business_date
from app.services.sync import start_sync

log = logging.getLogger("uvicorn.error")


def scheduler_tick(session: Session, client: IESClient) -> int:
    """Start syncs for yesterday and today for each site with an ACTIVE consent. Returns how many started."""
    now = clock.now()
    started = 0
    site_ids = session.scalars(select(Consent.site_id).where(Consent.status == ConsentStatus.ACTIVE).distinct()).all()
    for site_id in site_ids:
        today = business_date(session.get(Site, site_id).timezone, now)
        for day in (today - timedelta(days=1), today):
            try:
                start_sync(session, client, site_id, day)
                started += 1
            except ServiceError as exc:  # e.g. no block yet just after midnight; try next tick
                log.info("scheduler: site %s %s skipped: %s", site_id, day, exc.message)
    return started


def _tick() -> None:
    with SessionLocal() as session:
        scheduler_tick(session, default_client())


def interval_seconds() -> float:
    """Sync once per meter block: 15 real minutes, or N seconds under the fast test clock."""
    return clock.seconds_per_block() or config.SCHEDULER_INTERVAL_MIN * 60


async def run_scheduler(stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await asyncio.to_thread(_tick)
        except Exception:  # keep the loop alive; the next tick retries
            log.exception("scheduler tick failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval_seconds())
        except TimeoutError:
            pass
