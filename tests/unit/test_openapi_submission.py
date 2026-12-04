from pathlib import Path

import yaml
from openapi_schema_validator import OAS30Validator


def test_submission_contract_keeps_routes_and_allowed_nulls():
    docs = Path(__file__).resolve().parents[2] / "docs/api"
    source = yaml.safe_load((docs / "openapi.yaml").read_text(encoding="utf-8"))
    submission = yaml.safe_load((docs / "openapi-3.0.yaml").read_text(encoding="utf-8"))
    assert submission["openapi"] == "3.0.3"

    def operations(doc):
        return {
            (path, method, spec["operationId"])
            for path, methods in doc["paths"].items()
            for method, spec in methods.items()
        }

    assert operations(source) == operations(submission)
    schemas = submission["components"]["schemas"]
    schema = schemas["UserUpdate"]["properties"]["full_name"]
    validator = OAS30Validator(schema)
    assert validator.is_valid(None) and validator.is_valid("Nguyen Van A")
    assert not validator.is_valid(123)
    assert (
        schemas["Body_import_scenario_api_v1_scenarios_import_post"]["properties"]["file"]["format"]
        == "binary"
    )
