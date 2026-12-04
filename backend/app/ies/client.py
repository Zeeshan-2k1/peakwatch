"""The IESClient interface: everything the backend needs from an IES provider network.

The rest of the backend depends on this Protocol, never on how it is implemented. Today
MockIESClient talks to mock_ies over HTTP; a real deployment would add an ONIX-backed
client with the same four methods. That is the only change.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class Discom:
    id: str
    name: str
    state: str


@dataclass(frozen=True)
class Discovery:
    meter_serial: str
    meter_did: str
    contract_demand_kva: float


class IESRejected(Exception):
    """The provider answered and said no (NACK or 4xx). The message is the provider's reason."""


class IESUnavailable(Exception):
    """The provider could not be reached or failed (network error or 5xx)."""


class IESClient(Protocol):
    def list_discoms(self) -> list[Discom]: ...

    def discover(self, discom_id: str, consumer_number: str) -> Discovery: ...

    def request_consent(self, discom_id: str, meter_did: str, data_from: datetime, duration_days: int) -> dict: ...

    def confirm(self, *, transaction_id: str, discom_id: str, meter_did: str,
                window_start: datetime, credential: dict) -> None:
        """Send a Beckn confirm for one day of INTERVAL data. Returns on ACK; the data
        arrives later through the on_confirm / on_status callbacks."""
