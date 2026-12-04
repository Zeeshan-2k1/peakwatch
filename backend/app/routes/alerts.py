"""Alert endpoints: list by state and acknowledge."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import clock
from app.db import get_session
from app.models import Alert, Site
from app.schemas import AlertOut, AlertState

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


def alert_out(alert: Alert, site_name: str) -> AlertOut:
    return AlertOut.model_validate({**{c: getattr(alert, c) for c in AlertOut.model_fields if c != "site_name"},
                                    "site_name": site_name})


@router.get("", response_model=list[AlertOut])
def list_alerts(state: AlertState = "open", session: Session = Depends(get_session)):
    query = select(Alert, Site.name).join(Site, Site.id == Alert.site_id).order_by(Alert.id.desc())
    if state == "open":
        query = query.where(Alert.closed_at.is_(None), Alert.acknowledged_at.is_(None))
    elif state == "acknowledged":
        query = query.where(Alert.closed_at.is_(None), Alert.acknowledged_at.is_not(None))
    elif state == "closed":
        query = query.where(Alert.closed_at.is_not(None))
    return [alert_out(a, name) for a, name in session.execute(query)]


@router.post("/{alert_id}/ack", response_model=AlertOut)
def acknowledge(alert_id: int, session: Session = Depends(get_session)):
    alert = session.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(404, "Alert not found")
    if alert.acknowledged_at is None:  # acknowledging twice keeps the first time
        alert.acknowledged_at = clock.utc_now()
        session.commit()
    return alert_out(alert, session.get(Site, alert.site_id).name)
