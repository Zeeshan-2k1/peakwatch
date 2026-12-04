"""IESClient that talks to the mock provider (mock_ies) over HTTP.

confirm() builds a real-shaped Beckn v2 envelope (field names from the IES setup-exchange
guide) carrying a MeterDataRequest/v0.6 and the consent credential. A real ONIX client would
send the same envelope to the local ONIX adapter instead, which signs and routes it.
"""
import uuid
from datetime import UTC, datetime

import httpx

from app import config
from app.ies.client import Discom, Discovery, IESRejected, IESUnavailable

DATASET_ITEM = "https://schema.nfh.global/DatasetItem/v1.1/context.jsonld"
READINGS = [{"value": "kWh imp block", "mode": "USAGE"}, {"value": "kVAh imp block", "mode": "USAGE"}]


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


class MockIESClient:
    def __init__(self, base_url: str = config.BPP_URI, transport: httpx.BaseTransport | None = None):
        self.base_url = base_url
        self._http = httpx.Client(base_url=base_url, transport=transport, timeout=10)

    def _call(self, method: str, path: str, json: dict | None = None):
        try:
            resp = self._http.request(method, path, json=json)
        except httpx.TransportError as exc:
            raise IESUnavailable(f"Mock IES unreachable: {exc}") from exc
        if resp.status_code >= 500:
            raise IESUnavailable(f"Mock IES error {resp.status_code}")
        if resp.status_code >= 400:
            body = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
            reason = body.get("error", {}).get("message") or body.get("detail") or resp.text
            raise IESRejected(str(reason))
        try:
            return resp.json()
        except ValueError as exc:
            raise IESUnavailable("Mock IES sent a reply that is not JSON") from exc

    def list_discoms(self) -> list[Discom]:
        return [Discom(d["id"], d["name"], d["state"]) for d in self._call("GET", "/registry")]

    def discover(self, discom_id: str, consumer_number: str) -> Discovery:
        found = self._call("POST", "/discover", {"discomId": discom_id, "consumerNumber": consumer_number})
        return Discovery(found["meterSerial"], found["meterDid"], float(found["contractDemandKva"]))

    def request_consent(self, discom_id: str, meter_did: str, data_from: datetime, duration_days: int) -> dict:
        return self._call("POST", "/consent", {
            "discomId": discom_id, "meterDid": meter_did, "granteeId": config.BAP_ID,
            "from": _iso(data_from), "durationDays": duration_days,
        })

    def confirm(self, *, transaction_id: str, discom_id: str, meter_did: str,
                window_start: datetime, credential: dict) -> None:
        envelope = {
            "context": {
                "networkId": config.NETWORK_ID,
                "version": "2.0.0",
                "action": "confirm",
                "bapId": config.BAP_ID,
                "bapUri": config.BAP_URI,
                "bppId": discom_id.removeprefix("did:web:"),
                "bppUri": self.base_url,
                "transactionId": transaction_id,
                "messageId": str(uuid.uuid4()),
                "timestamp": _iso(datetime.now(UTC)),
                "schemaContext": [DATASET_ITEM],
            },
            "message": {"contract": {"commitments": [{"resources": [{
                "id": "meterdata-interval",
                "resourceAttributes": {
                    "@context": DATASET_ITEM,
                    "@type": "DatasetItem",
                    "accessMethod": "INLINE",
                    "meterDataRequest": {
                        "@type": "MeterDataRequest",
                        "resources": [meter_did],
                        "scope": "ResourceOnly",
                        "from": _iso(window_start),
                        "duration": "P1D",
                        "capabilitiesRequested": {"profiles": [{"profileType": "IntervalProfile", "readings": READINGS}]},
                    },
                    # Assumption: the guide says "attached at confirm" without naming the field.
                    "credential": credential,
                },
            }]}]}},
        }
        self._call("POST", "/confirm", envelope)
