"""Mock IES provider (BPP) HTTP API. Beckn-shaped endpoints; everything here is a prototype mock.

/registry, /discover and /consent stand in for the DeDi lookup, the catalog search and the
DISCOM issuing a consent credential. They are plain JSON, not Beckn messages.
/confirm is Beckn-shaped: it ACKs at once, then a background task sends on_confirm and
on_status to the BAP, which is how the real flow delivers data asynchronously.
/_admin/faults lets the demo inject failures to show the backend's double-count protection.
"""
import logging
import os
import time
from datetime import datetime, timedelta

import httpx
from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from mock_ies import beckn, clock, credentials, generator, scenarios

# uvicorn configures this logger at INFO, so callback lines show in the service log.
log = logging.getLogger("uvicorn.error")

app = FastAPI(title="Mock IES provider (BPP) - prototype mock")
# The UI's "Mock IES controls" panel calls /_admin/faults straight from the browser.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.getenv("FRONTEND_ORIGIN", "http://localhost:5400")],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _env_bool(name: str) -> bool:
    return os.getenv(name, "false").lower() == "true"


# FAIL_NEXT, BAD_PAYLOAD and EXPIRED_CONSENT are one-shot: they hit the next confirm, then clear.
# DUPLICATE_ON_STATUS and DELAY_MS stay set until changed.
DEFAULT_FAULTS = {
    "DUPLICATE_ON_STATUS": _env_bool("DUPLICATE_ON_STATUS"),
    "DELAY_MS": int(os.getenv("DELAY_MS", "0")),
    "FAIL_NEXT": _env_bool("FAIL_NEXT"),
    "BAD_PAYLOAD": _env_bool("BAD_PAYLOAD"),
    "EXPIRED_CONSENT": _env_bool("EXPIRED_CONSENT"),
}
FAULTS = dict(DEFAULT_FAULTS)
ONE_SHOT = ("FAIL_NEXT", "BAD_PAYLOAD", "EXPIRED_CONSENT")

# Late backfill: deliveries per (meter, day). The first delivery of a dirty scenario is
# uncorrected; later ones are clean, as if the DISCOM's MDM had run VEE. Resets on restart.
DIRTY_FIRST = ("MISSING_BLOCKS", "SPIKE_GLITCH")
DELIVERIES: dict[tuple[str, object], int] = {}


class FaultsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    DUPLICATE_ON_STATUS: bool | None = None
    DELAY_MS: int | None = Field(default=None, ge=0, le=60_000)
    FAIL_NEXT: bool | None = None
    BAD_PAYLOAD: bool | None = None
    EXPIRED_CONSENT: bool | None = None


class DiscoverIn(BaseModel):
    discomId: str
    consumerNumber: str = Field(min_length=1)


class ConsentIn(BaseModel):
    discomId: str
    meterDid: str
    granteeId: str
    from_: datetime = Field(alias="from")
    durationDays: int = Field(gt=0, le=3650)


def _discom_or_404(discom_id: str) -> dict:
    discom = scenarios.discom(discom_id)
    if discom is None:
        raise HTTPException(404, "Unknown DISCOM")
    return discom


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "mock_ies", "mock": True}


@app.get("/registry")
def registry() -> list[dict]:
    return scenarios.DISCOMS


@app.post("/discover")
def discover(body: DiscoverIn) -> dict:
    _discom_or_404(body.discomId)
    rec = scenarios.lookup_consumer(body.discomId, body.consumerNumber.strip())
    return {
        "meterSerial": rec["meter_serial"],
        "meterDid": rec["meter_did"],
        # Mock-only field: IES has Customer.contractMaxDemandKw (kW); HT contracts are in kVA.
        "contractDemandKva": rec["contract_kva"],
        "offer": {
            "dataset": "MeterData/v0.6",
            "profiles": ["INTERVAL"],
            "accessMethod": "INLINE",
            "requiresCredential": "MeterDataRequestCredential",
        },
    }


@app.post("/consent")
def consent(body: ConsentIn) -> dict:
    discom = _discom_or_404(body.discomId)
    return credentials.issue(discom, body.granteeId, body.meterDid, body.from_, body.durationDays, clock.now())


@app.get("/_admin/faults")
def get_faults() -> dict:
    return FAULTS


@app.post("/_admin/faults")
def set_faults(body: FaultsIn) -> dict:
    FAULTS.update(body.model_dump(exclude_none=True))
    return FAULTS


def post_callback(url: str, body: dict) -> None:
    """Send one callback to the BAP. Never raises: a provider does not crash when a seeker is down."""
    try:
        httpx.post(url, json=body, timeout=10).raise_for_status()
        log.info("callback %s -> %s", body["context"]["action"], url)
    except httpx.HTTPError as exc:
        log.warning("callback %s -> %s failed: %s", body["context"]["action"], url, exc)


def _take_one_shots() -> dict:
    """Snapshot the faults for this exchange and clear the one-shot flags."""
    snapshot = dict(FAULTS)
    for name in ONE_SHOT:
        FAULTS[name] = False
    return snapshot


def deliver(ctx: dict, meter_did: str, day, faults: dict) -> None:
    time.sleep(faults["DELAY_MS"] / 1000)
    bap = ctx["bapUri"].rstrip("/")
    post_callback(f"{bap}/on_confirm", beckn.on_confirm(ctx))
    if faults["FAIL_NEXT"]:
        post_callback(f"{bap}/on_status", beckn.on_status_error(ctx, "DELIVERY_FAILED", "Mock provider could not read the meter (fault injected)"))
        return

    serial = scenarios.serial_from_did(meter_did)
    record = scenarios.meter_record(serial)
    key = (serial, day)
    DELIVERIES[key] = DELIVERIES.get(key, 0) + 1
    dirty = DELIVERIES[key] == 1 and record["scenario"] in DIRTY_FIRST
    blocks = generator.day_blocks(serial, day, record["contract_kva"], record["scenario"], dirty)
    payload = generator.to_meter_data(meter_did, day, blocks, generator.elapsed_blocks(day, clock.now()))

    if faults["BAD_PAYLOAD"]:
        # Wrong meter and an interval id outside the day: the BAP must reject this.
        payload[1]["meterRefs"] = [{"scheme": "DID", "value": meter_did + "-WRONG"}]
        payload[1]["intervals"].append({"id": 500, "payloads": [1.0, 1.0]})

    body = beckn.on_status(ctx, payload)
    post_callback(f"{bap}/on_status", body)
    if faults["DUPLICATE_ON_STATUS"]:
        post_callback(f"{bap}/on_status", body)


def _nack(code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=400, content=beckn.nack(code, message))


@app.post("/confirm")
def confirm(envelope: dict, background: BackgroundTasks):
    try:
        ctx = envelope["context"]
        attrs = envelope["message"]["contract"]["commitments"][0]["resources"][0]["resourceAttributes"]
        request = attrs["meterDataRequest"]
        meter_did = request["resources"][0]
        window_start = datetime.fromisoformat(request["from"])
        _ = ctx["transactionId"], ctx["bapUri"]  # both needed to call the BAP back
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        return _nack("BAD_REQUEST", f"malformed confirm: {exc}")

    # This mock serves exactly one IST day per exchange.
    day = window_start.astimezone(generator.IST).date()
    if request.get("duration") != "P1D" or window_start.astimezone(generator.IST).time() != datetime.min.time():
        return _nack("BAD_REQUEST", "request must cover exactly one IST calendar day (from = IST midnight, duration P1D)")

    faults = _take_one_shots()
    now = clock.now()
    problem = credentials.verify(attrs.get("credential"), meter_did, window_start, window_start + timedelta(days=1), now)
    if faults["EXPIRED_CONSENT"]:
        problem = "credential expired (fault injected)"
    if problem:
        return _nack("CONSENT_INVALID", problem)

    background.add_task(deliver, ctx, meter_did, day, faults)
    return beckn.ack()
