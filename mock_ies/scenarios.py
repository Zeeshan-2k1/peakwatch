"""The mock DISCOMs' records: a stand-in for a DeDi registry lookup plus each DISCOM's customer master.

DISCOM names are real IES pilot DISCOMs used as labels only. Every consumer number, meter and
contract value here is fictional (prefixed MOCK-).
"""
import hashlib

DISCOMS = [
    {"id": "did:web:dgvcl.mock-discom.example", "name": "DGVCL", "state": "Gujarat"},
    {"id": "did:web:apepdcl.mock-discom.example", "name": "APEPDCL", "state": "Andhra Pradesh"},
    {"id": "did:web:pvvnl.mock-discom.example", "name": "PVVNL", "state": "Uttar Pradesh"},
]
for _d in DISCOMS:
    _d["bppId"] = _d["id"].removeprefix("did:web:")

SCENARIOS = ("NORMAL", "NEAR_LIMIT", "BREACH", "MISSING_BLOCKS", "SPIKE_GLITCH")

# Keyed by meter serial. seed/seed.py creates matching (unlinked) sites in the backend.
SEEDED = {
    "MOCK-MTR-GJ-0001": {"discom_id": "did:web:dgvcl.mock-discom.example", "consumer_number": "MOCK-GJ-HT-0001", "contract_kva": 1500, "scenario": "BREACH"},
    "MOCK-MTR-AP-0001": {"discom_id": "did:web:apepdcl.mock-discom.example", "consumer_number": "MOCK-AP-HT-0001", "contract_kva": 1200, "scenario": "NEAR_LIMIT"},
    "MOCK-MTR-GJ-0002": {"discom_id": "did:web:dgvcl.mock-discom.example", "consumer_number": "MOCK-GJ-HT-0002", "contract_kva": 800, "scenario": "NORMAL"},
    "MOCK-MTR-UP-0001": {"discom_id": "did:web:pvvnl.mock-discom.example", "consumer_number": "MOCK-UP-HT-0001", "contract_kva": 1000, "scenario": "SPIKE_GLITCH"},
    "MOCK-MTR-AP-0002": {"discom_id": "did:web:apepdcl.mock-discom.example", "consumer_number": "MOCK-AP-HT-0002", "contract_kva": 650, "scenario": "MISSING_BLOCKS"},
}


def discom(discom_id: str) -> dict | None:
    return next((d for d in DISCOMS if d["id"] == discom_id), None)


def meter_did(discom_id: str, meter_serial: str) -> str:
    # IES convention: did:web:<discom-domain>:meters:<existing-meter-serial>
    return f"{discom_id}:meters:{meter_serial}"


def serial_from_did(did: str) -> str:
    return did.rsplit(":meters:", 1)[-1]


def meter_record(meter_serial: str) -> dict:
    """Contract and scenario for a meter. Unknown meters are derived from the serial alone,
    so an auto-provisioned meter survives a mock restart without any stored state."""
    if meter_serial in SEEDED:
        rec = SEEDED[meter_serial]
        return {"contract_kva": rec["contract_kva"], "scenario": rec["scenario"]}
    bucket = int(hashlib.sha256(meter_serial.encode()).hexdigest()[:4], 16) % 15
    return {"contract_kva": 300 + bucket * 100, "scenario": "NORMAL"}


def lookup_consumer(discom_id: str, consumer_number: str) -> dict:
    """Resolve a consumer connection to its meter. Any unknown consumer number is
    auto-provisioned with a deterministic fictional meter, so "Add site" always works."""
    serial = next(
        (s for s, r in SEEDED.items() if r["discom_id"] == discom_id and r["consumer_number"] == consumer_number),
        None,
    )
    if serial is None:
        digest = hashlib.sha256(f"{discom_id}:{consumer_number}".encode()).hexdigest()
        serial = "MOCK-MTR-" + digest[:8].upper()
    return {"meter_serial": serial, "meter_did": meter_did(discom_id, serial), **meter_record(serial)}
