"""The frontend's client-side name checks share their cases with the backend validators."""

import json
from pathlib import Path

import pytest

from app.validators import bucket_name, postgres_database_name

CASES = json.loads(
    (
        Path(__file__).resolve().parents[2]
        / "frontend/src/lib/resource-name-cases.json"
    ).read_text()
)


@pytest.mark.parametrize("name", CASES["database"]["valid"])
def test_valid_database_names(name: str) -> None:
    assert postgres_database_name(name) == name


@pytest.mark.parametrize("name", CASES["database"]["invalid"])
def test_invalid_database_names(name: str) -> None:
    with pytest.raises(ValueError):
        postgres_database_name(name)


@pytest.mark.parametrize("name", CASES["bucket"]["valid"])
def test_valid_bucket_names(name: str) -> None:
    assert bucket_name(name) == name


@pytest.mark.parametrize("name", CASES["bucket"]["invalid"])
def test_invalid_bucket_names(name: str) -> None:
    with pytest.raises(ValueError):
        bucket_name(name)
