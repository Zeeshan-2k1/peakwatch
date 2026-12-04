"""IES callback endpoints (BAP side). The provider posts on_confirm and on_status here.

Always ACK once the message is handled, including duplicates and unknown transactions: the
provider did its job, and our own idempotency rules decide what (if anything) is stored.
A real ONIX adapter would forward the same Beckn bodies here, so these routes do not change.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_session
from app.services.sync import handle_on_confirm, handle_on_status

router = APIRouter(prefix="/ies", tags=["ies-callbacks"])
ACK = {"message": {"ack": {"status": "ACK"}}}


@router.post("/on_confirm")
def on_confirm(body: dict, session: Session = Depends(get_session)) -> dict:
    handle_on_confirm(session, body)
    return ACK


@router.post("/on_status")
def on_status(body: dict, session: Session = Depends(get_session)) -> dict:
    handle_on_status(session, body)
    return ACK
