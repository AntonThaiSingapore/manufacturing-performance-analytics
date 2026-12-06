import csv
import json
from pathlib import Path

import pytest

from src.config import DATA, ROOT
from src.etl import build
from src.queries import Analytics


@pytest.fixture(scope="session")
def controls():
    return json.loads((ROOT / "docs/validation_summary_v2.json").read_text())


@pytest.fixture(scope="session")
def database(tmp_path_factory):
    return build(tmp_path_factory.mktemp("analytics") / "manufacturing.duckdb")


@pytest.fixture
def analytics(database):
    with Analytics(database) as analytics:
        yield analytics


def read_rows(path):
    with Path(path).open(newline="") as file:
        return list(csv.DictReader(file))


@pytest.fixture(scope="session")
def bronze():
    names = ("production_records", "downtime_records", "maintenance_records", "reject_records")
    return {name: read_rows(DATA / "raw" / f"{name}.csv") for name in names}
