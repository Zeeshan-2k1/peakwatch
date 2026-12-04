import importlib.util
from pathlib import Path

from app.models import Organization, Site

SEED_PATH = Path(__file__).resolve().parents[2] / "seed" / "seed.py"


def _load_seed():
    spec = importlib.util.spec_from_file_location("seed_script", SEED_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_seed_is_idempotent(session):
    seed = _load_seed()
    assert seed.seed(session) == 5
    assert seed.seed(session) == 0
    sites = session.query(Site).all()
    assert len(sites) == 5
    assert session.query(Organization).count() == 1
    assert all(s.meter_did is None for s in sites)
    breach = next(s for s in sites if s.consumer_number == "MOCK-GJ-HT-0001")
    assert breach.contract_demand_kva == breach.entered_contract_kva == 1500
    assert breach.state == "Gujarat" and breach.discom_name == "DGVCL"
