"""Read the terms out of a (stub) MeterDataRequestCredential.

Only the fields the backend relies on are read: the credential id, the issuer, and the data
scope (credentialSubject.meterDataRequest.from + duration), capped at the credential's expiry.
No signature check: the mock's credential is a labelled stub.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.ies.payloads import PayloadError


@dataclass(frozen=True)
class ConsentTerms:
    credential_ref: str
    issued_by: str
    valid_from: datetime
    valid_until: datetime
    scope_profile: str


def _days(duration: str) -> int:
    if not (duration.startswith("P") and duration.endswith("D")):
        raise ValueError(f"unsupported duration {duration!r}")
    return int(duration[1:-1])


def read_terms(vc: dict) -> ConsentTerms:
    try:
        req = vc["credentialSubject"]["meterDataRequest"]
        scope_from = datetime.fromisoformat(req["from"])
        scope_until = scope_from + timedelta(days=_days(req["duration"]))
        expires = datetime.fromisoformat(vc["validUntil"])
        return ConsentTerms(
            credential_ref=vc["id"],
            issued_by=vc["issuer"]["id"],
            valid_from=scope_from,
            valid_until=min(scope_until, expires),
            scope_profile="INTERVAL",
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise PayloadError(f"malformed consent credential: {exc}") from exc
