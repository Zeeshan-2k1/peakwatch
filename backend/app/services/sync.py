"""One site-day exchange, end to end: request it (start_sync), then handle the provider's callbacks.

start_sync sends a Beckn confirm and returns at once (the API answers 202). The data arrives
later in on_status, which is where the idempotency rules live:

- a duplicate on_status for an exchange that is already DELIVERED changes nothing;
- two copies arriving at the same moment are settled by a compare-and-set on the exchange row;
- storing rows, grading quality and counting the transaction happen in ONE DB transaction,
  so either all of it is saved or none of it is.
"""
import json
import logging
import uuid
from datetime import date

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app import clock, config
from app.ies.client import IESClient, IESRejected, IESUnavailable
from app.ies.payloads import PayloadError, parse_interval_profile, parse_on_confirm, parse_on_status
from app.models import (
    DataQualityReport, ExchangeStatus, IesExchange, IntervalReading, Outcome, Site, SyncAttempt, ValidationStatus,
)
from app.services import ServiceError, alerts
from app.services.demand import block_demand, business_date, day_window
from app.services.linking import active_consent, has_active_consent
from app.services.quality import elapsed_blocks, find_spikes, grade, is_day_complete, quality_metrics
from app.services.transactions import record_transaction

log = logging.getLogger("uvicorn.error")


def _log_attempt(session: Session, site_id: int, day: date, outcome: str, detail: str) -> str:
    session.add(SyncAttempt(site_id=site_id, window_date=day, outcome=outcome, detail=detail))
    session.commit()
    return outcome


def _fail(session: Session, exchange: IesExchange, day: date, outcome: str, error: str) -> str:
    """Mark the exchange FAILED, unless it already finished (a late failure must never
    overwrite a delivery that was stored and counted). Returns the outcome logged."""
    txn = exchange.ies_transaction_id
    failed = session.execute(
        update(IesExchange)
        .where(IesExchange.id == exchange.id, IesExchange.status.in_([ExchangeStatus.REQUESTED, ExchangeStatus.CONFIRMED]))
        .values(status=ExchangeStatus.FAILED, error=error, updated_at=clock.utc_now())
    ).rowcount
    if not failed:
        session.rollback()
        return _log_attempt(session, exchange.site_id, day, Outcome.DUPLICATE_CALLBACK, f"txn {txn}: already finished; late failure ignored ({error})")
    return _log_attempt(session, exchange.site_id, day, outcome, f"txn {txn}: {error}")


def start_sync(session: Session, client: IESClient, site_id: int, day: date) -> IesExchange:
    """Ask the provider for one day of INTERVAL data. Returns the exchange (REQUESTED, or FAILED if refused)."""
    site = session.get(Site, site_id)
    if site is None:
        raise ServiceError(404, "Site not found")
    if not site.meter_did:
        raise ServiceError(409, "Link the site first")
    now = clock.now()
    if day > business_date(site.timezone, now):
        raise ServiceError(400, "Cannot sync a future date")
    if elapsed_blocks(day, site.timezone, now) == 0:
        raise ServiceError(400, "No complete 15-minute block yet for today")
    start, end = day_window(site.timezone, day)
    consent = active_consent(session, site.id, start, end, now)
    if consent is None:
        session.commit()  # keep any consent just marked EXPIRED
        if not has_active_consent(session, site.id, now):
            # Nothing covers today either: the permission itself lapsed, and re-linking renews it.
            raise ServiceError(409, "Consent expired: press Renew consent")
        raise ServiceError(409, f"No active consent covers {day}")

    exchange = IesExchange(ies_transaction_id=str(uuid.uuid4()), site_id=site.id, window_start=start, window_end=end)
    session.add(exchange)
    session.commit()  # saved before confirm, because the callbacks may arrive before confirm returns

    try:
        client.confirm(transaction_id=exchange.ies_transaction_id, discom_id=site.discom_id,
                       meter_did=site.meter_did, window_start=start, credential=json.loads(consent.credential_json))
    except IESRejected as exc:
        _fail(session, exchange, day, Outcome.FAILED, str(exc))
    except IESUnavailable as exc:
        if _fail(session, exchange, day, Outcome.FAILED, "Mock IES unreachable") == Outcome.FAILED:
            raise ServiceError(502, "Mock IES unreachable") from exc
        # The data arrived even though confirm timed out on our side: nothing failed.
    session.refresh(exchange)  # _fail updates the row directly; return what is stored now
    return exchange


def handle_on_confirm(session: Session, body: dict) -> None:
    try:
        txn = parse_on_confirm(body)
    except PayloadError as exc:
        log.warning("on_confirm ignored: %s", exc)
        return
    session.execute(
        update(IesExchange)
        .where(IesExchange.ies_transaction_id == txn, IesExchange.status == ExchangeStatus.REQUESTED)
        .values(status=ExchangeStatus.CONFIRMED, updated_at=clock.utc_now())
    )
    session.commit()


def handle_on_status(session: Session, body: dict) -> str:
    """Ingest a delivery. Returns the sync_attempts outcome. Never raises for bad provider input."""
    try:
        callback = parse_on_status(body)
    except PayloadError as exc:
        log.warning("on_status ignored: %s", exc)
        return Outcome.UNKNOWN_TRANSACTION
    exchange = session.scalar(select(IesExchange).where(IesExchange.ies_transaction_id == callback.transaction_id))
    if exchange is None:
        log.warning("on_status for unknown transaction %s ignored", callback.transaction_id)
        return Outcome.UNKNOWN_TRANSACTION
    site = session.get(Site, exchange.site_id)
    day = business_date(site.timezone, exchange.window_start)
    txn = exchange.ies_transaction_id

    if exchange.status == ExchangeStatus.DELIVERED:
        return _log_attempt(session, site.id, day, Outcome.DUPLICATE_CALLBACK, f"txn {txn}: already delivered; ignored")
    if callback.error:
        return _fail(session, exchange, day, Outcome.FAILED, callback.error)
    try:
        delivered = parse_interval_profile(callback.data_payload, site.meter_did, exchange.window_start)
    except PayloadError as exc:
        return _fail(session, exchange, day, Outcome.VALIDATION_ERROR, str(exc))

    outcome, detail = _store_and_count(session, site, exchange, day, delivered)
    if outcome == Outcome.DUPLICATE_CALLBACK:
        return _log_attempt(session, site.id, day, outcome, f"txn {txn}: lost the race to a copy; ignored")
    session.add(SyncAttempt(site_id=site.id, window_date=day, outcome=outcome, detail=f"txn {txn}: {detail}"))
    session.commit()

    alerts.refresh_alerts(session, site, clock.now())
    return outcome


def _store_and_count(session: Session, site: Site, exchange: IesExchange, day: date, delivered: dict) -> tuple[str, str]:
    """The single DB transaction of an ingest. The caller commits; a lost race rolls back here."""
    # Compare-and-set, and the FIRST write of the transaction: pysqlite only sends BEGIN at the
    # first write, so this takes the write lock first. A simultaneous copy waits on the lock,
    # then matches 0 rows here. On Postgres the row lock gives the same result.
    claimed = session.execute(
        update(IesExchange)
        .where(IesExchange.id == exchange.id, IesExchange.status != ExchangeStatus.DELIVERED)
        .values(status=ExchangeStatus.DELIVERED, error=None, updated_at=clock.utc_now())
    ).rowcount
    if claimed == 0:
        session.rollback()
        return Outcome.DUPLICATE_CALLBACK, ""

    now = clock.now()
    expected = elapsed_blocks(day, site.timezone, now)
    block = (exchange.window_end - exchange.window_start) / config.BLOCKS_PER_DAY

    # Re-syncs replace the day's rows: the provider may have corrected them.
    session.execute(delete(IntervalReading).where(
        IntervalReading.site_id == site.id,
        IntervalReading.ts_start >= exchange.window_start,
        IntervalReading.ts_start < exchange.window_end,
    ))
    rows = {}
    for i in sorted(set(range(expected)) | set(delivered)):
        d = delivered.get(i)
        present = d is not None and d.kvah is not None
        rows[i] = IntervalReading(
            site_id=site.id, exchange_id=exchange.id, ts_start=exchange.window_start + i * block,
            kva_demand=block_demand(d.kvah) if present else None,
            kw=block_demand(d.kwh) if present else None,
            kwh=d.kwh if present else None,
            validation_status=d.validation_status if present else ValidationStatus.MISSING,
            suspect=bool(d and d.provider_suspect),
        )

    warn_kva = site.contract_demand_kva * site.warn_pct / 100
    spikes = find_spikes([rows[i].kva_demand for i in range(expected)], warn_kva)
    for i in spikes:
        rows[i].suspect = True
    session.add_all(rows.values())

    metrics = quality_metrics([rows[i].validation_status for i in range(expected)],
                              {i for i in range(expected) if rows[i].suspect})
    day_grade = grade(metrics)
    session.add(DataQualityReport(
        site_id=site.id, window_date=day, exchange_id=exchange.id, expected_intervals=metrics.expected,
        valid_intervals=metrics.valid, estimated_intervals=metrics.estimated, missing_intervals=metrics.missing,
        longest_gap_intervals=metrics.longest_gap, suspect_intervals=metrics.suspect, grade=day_grade,
    ))
    summary = f"{metrics.valid}/{metrics.expected} blocks, grade {day_grade}"

    if not is_day_complete(day, site.timezone, now):
        return Outcome.PARTIAL_DAY_NOT_COUNTED, f"{summary}; day not over yet"
    if metrics.completeness < config.MIN_COMPLETENESS_TO_COUNT:
        return Outcome.LOW_QUALITY_NOT_COUNTED, f"{summary}; below {config.MIN_COMPLETENESS_TO_COUNT:.0%} complete"
    if active_consent(session, site.id, exchange.window_start, exchange.window_end, now) is None:
        return Outcome.FAILED, f"{summary}; consent no longer covers this day"
    counted = record_transaction(session, site_id=site.id, window_date=day, ies_transaction_id=exchange.ies_transaction_id,
                                 exchange_id=exchange.id, rows_ingested=len(delivered))
    return (Outcome.COUNTED, summary) if counted else (Outcome.RESYNC, f"{summary}; site-day already counted, rows refreshed")
