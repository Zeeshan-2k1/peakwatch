"""The mock's output must validate against the official IES MeterData v0.6 JSON Schema."""
import json
from datetime import date
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from mock_ies import generator

SCHEMA = json.loads((Path(__file__).resolve().parents[1] / "vendor" / "MeterData-v0.6.schema.json").read_text())

# The schema's only remote $refs (Address, GeoJSONGeometry) belong to the CUSTOMER profile,
# which the mock never emits. Stub them so the test runs offline.
_STUB = Resource.from_contents({"$schema": "https://json-schema.org/draft/2020-12/schema"})
REGISTRY = Registry().with_resources([
    ("https://schema.nfh.global/Address/v2.0/attributes.yaml", _STUB),
    ("https://schema.nfh.global/GeoJSONGeometry/v2.0/attributes.yaml", _STUB),
])


def test_every_scenario_validates_against_official_schema():
    validator = Draft202012Validator(SCHEMA, registry=REGISTRY)
    for scenario in generator.SCENARIOS:
        for dirty in (True, False):
            bs = generator.day_blocks("MOCK-MTR-TEST", date(2026, 11, 19), 1000.0, scenario, dirty)
            md = generator.to_meter_data("did:web:x.example:meters:MOCK-MTR-TEST", date(2026, 11, 19), bs, 96)
            errors = list(validator.iter_errors(md))
            assert not errors, f"{scenario} dirty={dirty}: {errors[0].message}"


def test_schema_check_has_teeth():
    validator = Draft202012Validator(SCHEMA, registry=REGISTRY)
    bs = generator.day_blocks("MOCK-MTR-TEST", date(2026, 11, 19), 1000.0, "NORMAL", False)
    md = generator.to_meter_data("did:web:x.example:meters:MOCK-MTR-TEST", date(2026, 11, 19), bs, 96)
    del md[1]["intervalPeriod"]  # required by IntervalProfile
    assert list(validator.iter_errors(md))
