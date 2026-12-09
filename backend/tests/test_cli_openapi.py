"""The ``openapi`` CLI command prints the API schema without a server or database."""

import json

import pytest

from app import cli


def test_openapi_command_prints_schema_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["openapi"]) == 0
    schema = json.loads(capsys.readouterr().out)
    assert "/api/v2/services/overview" in schema["paths"]
    assert "ServicesOverviewResponse" in schema["components"]["schemas"]
