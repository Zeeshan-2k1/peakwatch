"""Seed the demo: one fictional organisation and five unlinked sites, one per mock scenario.

Consumer numbers and contract values match mock_ies/scenarios.py SEEDED, so linking a seeded
site finds its mock meter and shows no contract mismatch. Safe to run repeatedly.
"""
import sys
from pathlib import Path

# The seed lives outside backend/, so put the backend package on the path.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy.orm import Session  # noqa: E402

from app.db import SessionLocal, init_db  # noqa: E402
from app.models import Organization, Site  # noqa: E402

ORG_NAME = "Demo Manufacturing Co. (fictional)"

# (site name, DISCOM id, DISCOM name, state, consumer number, contract kVA) - all fictional.
SITES = [
    ("Vadodara Press Shop", "did:web:dgvcl.mock-discom.example", "DGVCL", "Gujarat", "MOCK-GJ-HT-0001", 1500),
    ("Visakhapatnam Foundry", "did:web:apepdcl.mock-discom.example", "APEPDCL", "Andhra Pradesh", "MOCK-AP-HT-0001", 1200),
    ("Surat Assembly", "did:web:dgvcl.mock-discom.example", "DGVCL", "Gujarat", "MOCK-GJ-HT-0002", 800),
    ("Meerut Machining", "did:web:pvvnl.mock-discom.example", "PVVNL", "Uttar Pradesh", "MOCK-UP-HT-0001", 1000),
    ("Kakinada Packaging", "did:web:apepdcl.mock-discom.example", "APEPDCL", "Andhra Pradesh", "MOCK-AP-HT-0002", 650),
]


def seed(session: Session) -> int:
    """Create the demo org and sites if the org does not exist yet. Returns sites created."""
    if session.query(Organization).filter_by(name=ORG_NAME).first():
        return 0
    org = Organization(name=ORG_NAME)
    session.add(org)
    session.flush()
    for name, discom_id, discom_name, state, consumer, kva in SITES:
        session.add(Site(
            org_id=org.id, name=name, discom_id=discom_id, discom_name=discom_name, state=state,
            consumer_number=consumer, contract_demand_kva=kva, entered_contract_kva=kva,
        ))
    session.commit()
    return len(SITES)


if __name__ == "__main__":
    init_db()
    with SessionLocal() as s:
        print(f"seed: {seed(s)} sites created")
