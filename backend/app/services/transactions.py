"""The energy transaction ledger. record_transaction() is the ONLY code that counts one.

Definition (OWNER DECISION; config.TRANSACTION_PROFILE, config.MIN_COMPLETENESS_TO_COUNT):
one energy transaction = one completed, consented, validated delivery of MeterData INTERVAL
data for one site covering one calendar day (a "site-day"), delivered through IES and stored.

It is counted only when all of these hold (checked by services/sync.handle_on_status):
  1. the exchange reached on_status with a delivered payload (not failed or empty);
  2. the payload passed validation (shape, meter, day, timestamps);
  3. the interval rows were persisted, in the same DB transaction as the count;
  4. an ACTIVE consent covered that site and day;
  5. the site-day is over (a partial "today" is monitored but not yet counted);
  6. completeness >= MIN_COMPLETENESS_TO_COUNT.

Why: the unit of value is usable, verified data for a whole day, not API calls or retries. So
the count is stable under retries and duplicate callbacks, and a poor delivery can still count
later, once, when a re-sync brings usable data.

Dedup is enforced by the database, not by checks in code:
UNIQUE(site_id, profile, window_date) and UNIQUE(ies_transaction_id).
"""
from collections import Counter
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import config
from app.models import EnergyTransaction, Site


def record_transaction(session: Session, *, site_id: int, window_date: date, ies_transaction_id: str,
                       exchange_id: int, rows_ingested: int) -> bool:
    """Count a site-day. Returns False (and changes nothing) if it was already counted.

    Runs inside the caller's DB transaction, so the count and the stored rows commit or roll
    back together. The SAVEPOINT means a duplicate only undoes this insert, not the caller's work.
    """
    try:
        with session.begin_nested():
            session.add(EnergyTransaction(
                site_id=site_id, profile=config.TRANSACTION_PROFILE, window_date=window_date,
                ies_transaction_id=ies_transaction_id, exchange_id=exchange_id, rows_ingested=rows_ingested,
            ))
            session.flush()
    except IntegrityError:
        return False
    return True


def ledger_metrics(session: Session, date_from: date | None, date_to: date | None) -> dict:
    """Counts for the ledger page, grouped by the data day (window_date)."""
    query = select(EnergyTransaction.window_date, Site.id, Site.name, Site.discom_name).join(
        Site, Site.id == EnergyTransaction.site_id)
    if date_from:
        query = query.where(EnergyTransaction.window_date >= date_from)
    if date_to:
        query = query.where(EnergyTransaction.window_date <= date_to)
    # shortcut: grouping in Python keeps the code portable across SQLite/Postgres;
    # move to SQL GROUP BY if the ledger grows past ~100k rows.
    rows = session.execute(query).all()

    per_day = Counter(r.window_date for r in rows)
    per_week = Counter("{}-W{:02d}".format(*r.window_date.isocalendar()[:2]) for r in rows)
    per_site = Counter((r.id, r.name) for r in rows)
    per_discom = Counter(r.discom_name for r in rows)
    active = len(per_site)
    return {
        "total": len(rows),
        "per_day": [{"date": d, "count": n} for d, n in sorted(per_day.items())],
        "per_week": [{"week": w, "count": n} for w, n in sorted(per_week.items())],
        "per_site": [{"site_id": sid, "site_name": name, "count": n} for (sid, name), n in sorted(per_site.items())],
        "per_discom": [{"discom_name": d, "count": n} for d, n in sorted(per_discom.items())],
        "active_sites": active,
        "per_active_site": len(rows) / active if active else 0.0,
    }
