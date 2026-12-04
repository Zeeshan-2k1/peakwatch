"""Definition-of-done guard: only services/transactions.py may create ledger rows."""
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
ALLOWED = {APP / "services" / "transactions.py", APP / "models.py"}


def test_only_record_transaction_inserts():
    offenders = [p for p in APP.rglob("*.py") if "EnergyTransaction(" in p.read_text() and p not in ALLOWED]
    assert offenders == []
    models = (APP / "models.py").read_text()
    assert models.count("EnergyTransaction(") == 1  # the class definition only
