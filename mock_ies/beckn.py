"""Builders for Beckn v2 message bodies (field names from the IES setup-exchange guide, Appendix A).

transactionId stays the same for the whole exchange. on_confirm answers confirm, so it reuses
confirm's messageId; on_status is sent unprompted, so it gets a new one.
"""
import uuid
from datetime import UTC, datetime

DATASET_ITEM = "https://schema.nfh.global/DatasetItem/v1.1/context.jsonld"


def ack() -> dict:
    return {"message": {"ack": {"status": "ACK"}}}


def nack(code: str, message: str) -> dict:
    return {"message": {"ack": {"status": "NACK"}}, "error": {"code": code, "message": message}}


def callback_context(ctx: dict, action: str, new_message: bool) -> dict:
    out = dict(ctx, action=action, timestamp=datetime.now(UTC).isoformat().replace("+00:00", "Z"))
    if new_message:
        out["messageId"] = str(uuid.uuid4())
    return out


def _resource(attributes: dict) -> dict:
    return {"commitments": [{"resources": [{"id": "meterdata-interval", "resourceAttributes": attributes}]}]}


def on_confirm(ctx: dict) -> dict:
    attrs = {"@context": DATASET_ITEM, "@type": "DatasetItem", "accessMethod": "INLINE"}
    contract = {"id": ctx["transactionId"], "status": {"code": "CONFIRMED"}} | _resource(attrs)
    return {"context": callback_context(ctx, "on_confirm", new_message=False), "message": {"contract": contract}}


def on_status(ctx: dict, data_payload: list) -> dict:
    attrs = {"@context": DATASET_ITEM, "@type": "DatasetItem", "accessMethod": "INLINE", "dataPayload": data_payload}
    contract = {"id": ctx["transactionId"], "status": {"code": "DELIVERED"}} | _resource(attrs)
    return {"context": callback_context(ctx, "on_status", new_message=True), "message": {"contract": contract}}


def on_status_error(ctx: dict, code: str, message: str) -> dict:
    return {"context": callback_context(ctx, "on_status", new_message=True), "error": {"code": code, "message": message}}
