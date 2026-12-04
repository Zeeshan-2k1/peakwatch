"""Test-only builders for Beckn callbacks and MeterData/v0.6 payloads.

Deliberately independent of mock_ies: backend tests must not depend on the mock's code.
"""
from datetime import datetime, timedelta

DATASET = "https://schema.nfh.global/DatasetItem/v1.1/context.jsonld"


def meter_data(meter_did: str, day_start: datetime, kvas: list, estimated: frozenset | set = frozenset()) -> list:
    """Compact INTERVAL payload; kvas[i] is block i's kVA (None = block absent)."""
    intervals = []
    for i, kva in enumerate(kvas):
        if kva is None:
            continue
        kvah = kva / 4
        row = {"id": i, "payloads": [round(kvah * 0.95, 4), kvah]}
        if i in estimated:
            row["overrides"] = [{"descriptorIndex": 0, "validationStatus": "ESTIMATED"},
                                {"descriptorIndex": 1, "validationStatus": "ESTIMATED"}]
        intervals.append(row)
    return [
        {"profileType": "DESCRIPTOR", "id": "DESC", "payloadDescriptorSets": [{
            "name": "IntervalLoadSurveySet",
            "payloadDescriptors": [{"readingType": "kWh imp block", "unit": "kWh"},
                                   {"readingType": "kVAh imp block", "unit": "kVAh"}],
            "compactSequences": [{"name": "IntervalEnergySeq", "sequenceItems": [
                {"readingType": "kWh imp block", "attribute": "value"},
                {"readingType": "kVAh imp block", "attribute": "value"}]}],
        }]},
        {"profileType": "INTERVAL", "meterRefs": [{"scheme": "DID", "value": meter_did}],
         "payloadDescriptorSetRef": "IntervalLoadSurveySet", "compactSequenceRef": "IntervalEnergySeq",
         "intervalPeriod": {"start": day_start.isoformat(), "duration": "PT15M"}, "intervals": intervals},
    ]


def on_status_body(txn_id: str, data_payload: list | None = None, error: tuple[str, str] | None = None) -> dict:
    body = {"context": {"action": "on_status", "transactionId": txn_id, "messageId": "m-status"}}
    if error:
        body["error"] = {"code": error[0], "message": error[1]}
    else:
        body["message"] = {"contract": {"commitments": [{"resources": [{"resourceAttributes": {
            "@context": DATASET, "@type": "DatasetItem", "accessMethod": "INLINE", "dataPayload": data_payload}}]}]}}
    return body


def on_confirm_body(txn_id: str) -> dict:
    return {"context": {"action": "on_confirm", "transactionId": txn_id, "messageId": "m-confirm"}, "message": {}}


def stub_vc(meter_did: str, data_from: datetime, days: int, valid_until: datetime | None = None) -> dict:
    until = valid_until or data_from + timedelta(days=days)
    return {
        "id": "urn:uuid:test-vc",
        "type": ["VerifiableCredential", "MeterDataRequestCredential"],
        "issuer": {"id": "did:web:dgvcl.mock-discom.example", "name": "DGVCL (mock)"},
        "validFrom": data_from.isoformat(),
        "validUntil": until.isoformat(),
        "credentialSubject": {"id": "peakwatch.mock-bap.example", "meterDataRequest": {
            "resources": [meter_did], "from": data_from.isoformat(), "duration": f"P{days}D",
            "capabilitiesRequested": {"profiles": [{"profileType": "IntervalProfile"}]}}},
        "proof": {"proofValue": "STUB-NOT-SIGNED"},
    }
