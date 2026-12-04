"""Deterministic fake meter data in the real MeterData/v0.6 INTERVAL shape.

Each site-day is seeded by (meter serial, date), so the same request always returns the same
numbers. The load shape is a typical factory day: low at night, ramp-up, a day-shift plateau
with a lunch dip, then ramp-down. Scenarios bend that shape to trigger each demo case.
All values are fictional.
"""
import random
from dataclasses import dataclass
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
BLOCKS_PER_DAY = 96
BLOCK_MINUTES = 15

SCENARIOS = ("NORMAL", "NEAR_LIMIT", "BREACH", "MISSING_BLOCKS", "SPIKE_GLITCH")

# Real v0.6 names, from the official IntervalProfile example and IES codes.json.
DESCRIPTOR_SET = "IntervalLoadSurveySet"
COMPACT_SEQUENCE = "IntervalEnergySeq"
KWH_BLOCK = "kWh imp block"    # OBIS 1.0.1.29.0.255
KVAH_BLOCK = "kVAh imp block"  # OBIS 1.0.9.29.0.255

# Load shape, as fractions of contract demand.
NIGHT = 0.30
LUNCH_DIP = 0.15
NOISE = 0.02
PLATEAU = {"NORMAL": 0.70, "NEAR_LIMIT": 0.86, "BREACH": 0.88, "MISSING_BLOCKS": 0.70, "SPIKE_GLITCH": 0.70}

# Scenario details (block index = minutes since IST midnight / 15).
BREACH_BURST = {43: 1.02, 44: 1.08, 45: 1.12, 46: 1.05}  # 10:45-11:45, sustained, not a lone spike
MISSING_RANGE = range(32, 56)                              # 08:00-14:00 lost in the first delivery
ESTIMATED_RANGE = range(60, 64)                            # 15:00-16:00 filled by the HES (VEE)
GLITCH_BLOCK, GLITCH_FRACTION = 57, 1.40                   # 14:15, one implausible reading


@dataclass(frozen=True)
class Block:
    index: int
    kvah: float | None  # None = block missing from the delivery
    kwh: float | None
    estimated: bool = False


def _shape(hour: float, plateau: float) -> float:
    if hour < 6 or hour >= 22:
        return NIGHT
    if hour < 9:
        return NIGHT + (plateau - NIGHT) * (hour - 6) / 3
    if 13 <= hour < 14:
        return plateau - LUNCH_DIP
    if hour < 18:
        return plateau
    return plateau + (NIGHT - plateau) * (hour - 18) / 4


def day_blocks(meter_serial: str, day: date, contract_kva: float, scenario: str, dirty: bool) -> list[Block]:
    """96 blocks for one site-day. `dirty` only matters for MISSING_BLOCKS and SPIKE_GLITCH:
    it is the first, uncorrected delivery (see main.deliver)."""
    # A string seed is hashed deterministically by random (unlike hash()), so runs repeat exactly.
    rng = random.Random(f"{meter_serial}:{day.isoformat()}")
    plateau = PLATEAU[scenario]
    fractions = [_shape(i / 4, plateau) + rng.uniform(-NOISE, NOISE) for i in range(BLOCKS_PER_DAY)]
    power_factors = [rng.uniform(0.92, 0.98) for _ in range(BLOCKS_PER_DAY)]

    if scenario == "NEAR_LIMIT":
        fractions[rng.randrange(40, 50)] = rng.uniform(0.92, 0.97)
    elif scenario == "BREACH":
        for i, f in BREACH_BURST.items():
            fractions[i] = f + rng.uniform(-0.01, 0.01)
    elif scenario == "SPIKE_GLITCH" and dirty:
        fractions[GLITCH_BLOCK] = GLITCH_FRACTION

    blocks = []
    for i, f in enumerate(fractions):
        if scenario == "MISSING_BLOCKS" and dirty and i in MISSING_RANGE:
            blocks.append(Block(i, None, None))
            continue
        kvah = round(f * contract_kva / 4, 4)  # kVA held for 15 min = kVA / 4 kVAh
        estimated = scenario == "MISSING_BLOCKS" and dirty and i in ESTIMATED_RANGE
        blocks.append(Block(i, kvah, round(kvah * power_factors[i], 4), estimated))
    return blocks


def elapsed_blocks(day: date, now: datetime) -> int:
    """Blocks of `day` that have fully ended by `now` (IST): the mock never delivers the future."""
    now_ist = now.astimezone(IST)
    if day < now_ist.date():
        return BLOCKS_PER_DAY
    if day > now_ist.date():
        return 0
    return (now_ist.hour * 60 + now_ist.minute) // BLOCK_MINUTES


def _estimated_overrides() -> list[dict]:
    return [
        {"descriptorIndex": i, "validationStatus": "ESTIMATED", "source": "ESTIMATED",
         "changeMethod": "linear-interpolation", "failCode": "VEE-MISSING-INTERVAL"}
        for i in (0, 1)
    ]


def to_meter_data(meter_did: str, day: date, blocks: list[Block], count: int) -> list[dict]:
    """The MeterData/v0.6 payload: a descriptor dictionary plus one compact IntervalProfile.
    Only blocks with index < count are sent; missing blocks are simply absent, as in v0.6."""
    descriptors = {
        "@type": "PayloadDescriptorProfile",
        "profileType": "DESCRIPTOR",
        "id": "DESC-INTERVALPROFILE",
        "payloadDescriptorSets": [{
            "name": DESCRIPTOR_SET,
            "payloadDescriptors": [
                {"name": "Active energy import - block incremental (kWh)", "readingType": KWH_BLOCK,
                 "unit": "kWh", "flowDirection": "IMPORT", "reportedMode": "USAGE",
                 "obis": "1.0.1.29.0.255", "multiplier": 1.0, "accuracy": 0.5},
                {"name": "Apparent energy import - block incremental (kVAh)", "readingType": KVAH_BLOCK,
                 "unit": "kVAh", "flowDirection": "IMPORT", "reportedMode": "USAGE",
                 "obis": "1.0.9.29.0.255", "multiplier": 1.0, "accuracy": 0.5},
            ],
            "compactSequences": [{
                "name": COMPACT_SEQUENCE,
                "sequenceItems": [
                    {"readingType": KWH_BLOCK, "attribute": "value"},
                    {"readingType": KVAH_BLOCK, "attribute": "value"},
                ],
            }],
        }],
    }
    intervals = []
    for b in blocks[:count]:
        if b.kvah is None:
            continue
        row = {"id": b.index, "payloads": [b.kwh, b.kvah]}
        if b.estimated:
            row["overrides"] = _estimated_overrides()
        intervals.append(row)
    profile = {
        "@type": "IntervalProfile",
        "profileType": "INTERVAL",
        "meterRefs": [{"scheme": "DID", "value": meter_did}],
        "payloadDescriptorSetRef": DESCRIPTOR_SET,
        "compactSequenceRef": COMPACT_SEQUENCE,
        "intervalPeriod": {"start": datetime.combine(day, time(0), IST).isoformat(), "duration": "PT15M"},
        "intervals": intervals,
    }
    return [descriptors, profile]
