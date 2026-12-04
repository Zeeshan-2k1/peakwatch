"""Ledger (admin) endpoints: counted transactions, counts, and the sync-attempt log (which is not the ledger)."""
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import EnergyTransaction, Site, SyncAttempt
from app.schemas import AttemptOut, AttemptPage, MetricsOut, TransactionOut, TransactionPage
from app.services.transactions import ledger_metrics

router = APIRouter(prefix="/api/ledger", tags=["ledger"])


@router.get("/transactions", response_model=TransactionPage)
def transactions(page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                 session: Session = Depends(get_session)):
    total = session.scalar(select(func.count()).select_from(EnergyTransaction))
    rows = session.execute(
        select(EnergyTransaction, Site.name).join(Site, Site.id == EnergyTransaction.site_id)
        .order_by(EnergyTransaction.id.desc()).offset((page - 1) * page_size).limit(page_size))
    items = [TransactionOut(id=t.id, site_id=t.site_id, site_name=name, profile=t.profile, window_date=t.window_date,
                            ies_transaction_id=t.ies_transaction_id, rows_ingested=t.rows_ingested,
                            recorded_at=t.recorded_at) for t, name in rows]
    return TransactionPage(items=items, total=total, page=page, page_size=page_size)


@router.get("/metrics", response_model=MetricsOut)
def metrics(date_from: date | None = Query(None, alias="from"), date_to: date | None = Query(None, alias="to"),
            session: Session = Depends(get_session)):
    return ledger_metrics(session, date_from, date_to)


@router.get("/attempts", response_model=AttemptPage)
def attempts(page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
             session: Session = Depends(get_session)):
    total = session.scalar(select(func.count()).select_from(SyncAttempt))
    rows = session.execute(select(SyncAttempt, Site.name).join(Site, Site.id == SyncAttempt.site_id)
                           .order_by(SyncAttempt.id.desc()).offset((page - 1) * page_size).limit(page_size))
    items = [AttemptOut(id=a.id, site_id=a.site_id, site_name=name, window_date=a.window_date, outcome=a.outcome,
                        detail=a.detail, at=a.at) for a, name in rows]
    return AttemptPage(items=items, total=total, page=page, page_size=page_size)
