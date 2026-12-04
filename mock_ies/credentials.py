"""Stub MeterDataRequestCredential: issue at link time, check at confirm time.

Shaped like the official v0.6 example. It is NOT signed: proofValue is a literal marker and
there is no DeDi revocation lookup. The checks mirror the provider's list in the IES guide:
type, expiry, and that the requested scope sits inside the credential.
"""
import uuid
from datetime import datetime, timedelta

READINGS = [{"value": "kWh imp block", "mode": "USAGE"}, {"value": "kVAh imp block", "mode": "USAGE"}]


def _iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def _days(duration: str) -> int:
    # Only the "P<n>D" form is issued here, so only that form is parsed.
    if not (duration.startswith("P") and duration.endswith("D")):
        raise ValueError(f"unsupported duration {duration!r}")
    return int(duration[1:-1])


def issue(discom: dict, grantee_id: str, meter_did: str, data_from: datetime, duration_days: int, now: datetime) -> dict:
    data_until = data_from + timedelta(days=duration_days)
    return {
        "@context": [
            "https://www.w3.org/ns/credentials/v2",
            "https://india-energy-stack.github.io/ies-accelerator/schemas/MeterDataRequestCredential/v0.6/context.jsonld",
        ],
        "id": f"urn:uuid:{uuid.uuid4()}",
        "type": ["VerifiableCredential", "MeterDataRequestCredential"],
        "issuer": {"id": discom["id"], "name": f"{discom['name']} (mock)"},
        "validFrom": _iso(now),
        "validUntil": _iso(data_until),
        "credentialStatus": {
            "id": f"https://dedi.mock.example/query/{discom['id']}/vc-revocation-registry",
            "type": "dediregistry",
            "statusPurpose": "revocation",
            "statusListCredential": f"https://dedi.mock.example/lookup/{discom['id']}/vc-revocation-registry",
        },
        "credentialSubject": {
            "id": grantee_id,
            "meterDataRequest": {
                "@context": "https://india-energy-stack.github.io/ies-accelerator/schemas/MeterDataRequest/v0.6/context.jsonld",
                "@type": "MeterDataRequest",
                "resources": [meter_did],
                "scope": "ResourceOnly",
                "from": _iso(data_from),
                "duration": f"P{duration_days}D",
                "capabilitiesRequested": {"profiles": [{"profileType": "IntervalProfile", "readings": READINGS}]},
            },
        },
        "proof": {
            "type": "Ed25519Signature2020",
            "created": _iso(now),
            "verificationMethod": f"{discom['id']}#key-1",
            "proofPurpose": "assertionMethod",
            "proofValue": "STUB-NOT-SIGNED",
        },
    }


def verify(vc: dict | None, meter_did: str, window_start: datetime, window_end: datetime, now: datetime) -> str | None:
    """Return why the credential does not cover this request, or None if it does."""
    if not vc:
        return "credential missing"
    try:
        if "MeterDataRequestCredential" not in vc.get("type", []):
            return "not a MeterDataRequestCredential"
        if now >= datetime.fromisoformat(vc["validUntil"]):
            return "credential expired"
        req = vc["credentialSubject"]["meterDataRequest"]
        if meter_did not in req.get("resources", []):
            return "meter not in credential scope"
        scope_from = datetime.fromisoformat(req["from"])
        scope_until = scope_from + timedelta(days=_days(req["duration"]))
        if window_start < scope_from or window_end > scope_until:
            return "requested window outside credential scope"
        profiles = {p.get("profileType") for p in req.get("capabilitiesRequested", {}).get("profiles", [])}
        if "IntervalProfile" not in profiles:
            return "IntervalProfile not in credential scope"
    except (KeyError, TypeError, ValueError) as exc:
        return f"malformed credential: {exc}"
    return None
