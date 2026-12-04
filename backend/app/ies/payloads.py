"""Parse Beckn callbacks and validate the MeterData/v0.6 INTERVAL payload we rely on.

Pydantic checks the subset of fields the backend reads (not the whole schema; the mock's
output is checked against the full official schema in mock_ies/tests). On top of shape, the
delivery must be for the meter and day we asked for, at 15-minute cadence, with sane values.
Anything else raises PayloadError and the delivery is rejected, never half-stored.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, ValidationError

IST = ZoneInfo("Asia/Kolkata")
BLOCKS_PER_DAY = 96
BLOCK = timedelta(minutes=15)
KWH_BLOCK = "kWh imp block"    # OBIS 1.0.1.29.0.255
KVAH_BLOCK = "kVAh imp block"  # OBIS 1.0.9.29.0.255


class PayloadError(ValueError):
    """The provider's message is not something we can safely store."""


@dataclass(frozen=True)
class StatusCallback:
    transaction_id: str
    error: str | None
    data_payload: list | None


@dataclass(frozen=True)
class IntervalReading:
    ts_start: datetime
    kwh: float | None
    kvah: float | None
    validation_status: str  # OK / ESTIMATED / MISSING (our values, mapped from the v0.6 validationStatus)
    provider_suspect: bool


# --- Beckn envelope -------------------------------------------------------------

def _transaction_id(body: dict) -> str:
    try:
        txn = body["context"]["transactionId"]
    except (KeyError, TypeError) as exc:
        raise PayloadError("callback has no context.transactionId") from exc
    if not isinstance(txn, str) or not txn:
        raise PayloadError("callback has no context.transactionId")
    return txn


def parse_on_confirm(body: dict) -> str:
    return _transaction_id(body)


def parse_on_status(body: dict) -> StatusCallback:
    txn = _transaction_id(body)
    if body.get("error"):
        err = body["error"]
        text = f"{err.get('code', 'ERROR')}: {err.get('message', '')}" if isinstance(err, dict) else str(err)
        return StatusCallback(txn, text, None)
    try:
        attrs = body["message"]["contract"]["commitments"][0]["resources"][0]["resourceAttributes"]
        data = attrs["dataPayload"]
    except (KeyError, IndexError, TypeError):
        data = None  # rejected later by parse_interval_profile
    return StatusCallback(txn, None, data)


# --- MeterData/v0.6 subset --------------------------------------------------------

class _SequenceItem(BaseModel):
    readingType: str
    attribute: str = "value"


class _CompactSequence(BaseModel):
    name: str
    sequenceItems: list[_SequenceItem]


class _Descriptor(BaseModel):
    readingType: str
    multiplier: float = 1.0


class _DescriptorSet(BaseModel):
    name: str
    payloadDescriptors: list[_Descriptor] = []
    compactSequences: list[_CompactSequence] = []


class _DescriptorProfile(BaseModel):
    profileType: Literal["DESCRIPTOR"]
    payloadDescriptorSets: list[_DescriptorSet]


class _Override(BaseModel):
    descriptorIndex: int
    validationStatus: str | None = None


class _Interval(BaseModel):
    id: int
    payloads: list[Annotated[float, Field(allow_inf_nan=False)]]  # NaN/Infinity are never a reading
    overrides: list[_Override] = []


class _Ref(BaseModel):
    scheme: str
    value: str


class _Period(BaseModel):
    start: datetime
    duration: str


class _IntervalProfile(BaseModel):
    profileType: Literal["INTERVAL"]
    meterRefs: list[_Ref]
    payloadDescriptorSetRef: str
    compactSequenceRef: str
    intervalPeriod: _Period
    intervals: list[_Interval]


def _status(overrides: list[_Override]) -> tuple[str, bool]:
    states = {o.validationStatus for o in overrides}
    if "REJECTED" in states:
        return "MISSING", False   # unusable for billing, so treat as absent
    return ("ESTIMATED" if "ESTIMATED" in states else "OK"), "SUSPECT" in states


def parse_interval_profile(data_payload: list, meter_did: str, window_start: datetime) -> dict[int, IntervalReading]:
    """Validate one day's INTERVAL delivery and return its readings keyed by interval id."""
    if not isinstance(data_payload, list):
        raise PayloadError("dataPayload must be a MeterData/v0.6 array")
    try:
        profiles = [_IntervalProfile.model_validate(p) for p in data_payload if isinstance(p, dict) and p.get("profileType") == "INTERVAL"]
        descriptors = [_DescriptorProfile.model_validate(p) for p in data_payload if isinstance(p, dict) and p.get("profileType") == "DESCRIPTOR"]
    except ValidationError as exc:
        raise PayloadError(f"MeterData/v0.6 shape invalid: {exc.errors()[0]['msg']} at {exc.errors()[0]['loc']}") from exc
    if len(profiles) != 1:
        raise PayloadError("expected exactly one INTERVAL profile")
    profile = profiles[0]

    if meter_did not in {r.value for r in profile.meterRefs}:
        raise PayloadError("delivery is for a different meter")
    if profile.intervalPeriod.duration != "PT15M":
        raise PayloadError(f"unsupported cadence {profile.intervalPeriod.duration}; expected PT15M")
    if profile.intervalPeriod.start != window_start:
        raise PayloadError("delivery is for a different day than requested")

    descriptor_set = next((s for d in descriptors for s in d.payloadDescriptorSets
                           if s.name == profile.payloadDescriptorSetRef), None)
    sequence = next((seq for seq in (descriptor_set.compactSequences if descriptor_set else [])
                     if seq.name == profile.compactSequenceRef), None)
    if sequence is None:
        raise PayloadError("descriptor set or compact sequence named by the profile is missing")
    # shortcut: scaled registers (multiplier != 1) are refused rather than applied; support them
    # when a real provider sends them.
    if any(d.multiplier != 1 for d in descriptor_set.payloadDescriptors if d.readingType in (KWH_BLOCK, KVAH_BLOCK)):
        raise PayloadError("scaled registers (multiplier other than 1) are not supported")
    columns = [item.readingType for item in sequence.sequenceItems]
    if KWH_BLOCK not in columns or KVAH_BLOCK not in columns:
        raise PayloadError(f"payload must carry '{KWH_BLOCK}' and '{KVAH_BLOCK}'")
    kwh_col, kvah_col = columns.index(KWH_BLOCK), columns.index(KVAH_BLOCK)

    readings: dict[int, IntervalReading] = {}
    for interval in profile.intervals:
        if not 0 <= interval.id < BLOCKS_PER_DAY:
            raise PayloadError(f"interval id {interval.id} is outside the day")
        if interval.id in readings:
            raise PayloadError(f"interval id {interval.id} appears twice")
        if len(interval.payloads) < len(columns):
            raise PayloadError(f"interval {interval.id} has too few values")
        kwh, kvah = interval.payloads[kwh_col], interval.payloads[kvah_col]
        if kwh < 0 or kvah < 0:
            raise PayloadError(f"interval {interval.id} has negative energy")
        status, suspect = _status(interval.overrides)
        missing = status == "MISSING"
        readings[interval.id] = IntervalReading(
            ts_start=window_start + interval.id * BLOCK,
            kwh=None if missing else kwh,
            kvah=None if missing else kvah,
            validation_status=status,
            provider_suspect=suspect,
        )
    return readings
