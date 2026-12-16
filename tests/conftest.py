from pathlib import Path

import pytest

from app.connectors import SourceConfig
from app.db import init_db
from app.http import PoliteClient

FIXTURES = Path(__file__).parent / "fixtures"


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


@pytest.fixture
def client():
    c = PoliteClient("test-agent", min_delay=0, retries=0, respect_robots=False, sleep=lambda s: None)
    yield c
    c.close()


@pytest.fixture
def Session(tmp_path):
    return init_db(f"sqlite:///{tmp_path / 'test.db'}")


def cfg(type_: str, **options) -> SourceConfig:
    return SourceConfig(id=options.pop("id", "src"), name="Test", type=type_, options=options)
