from __future__ import annotations

from pathlib import Path

import pytest

from ne_loadforecast.config import Topology, get_topology

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def topology() -> Topology:
    return get_topology()


@pytest.fixture
def fixture_bytes() -> object:
    def _read(name: str) -> bytes:
        return (FIXTURES / name).read_bytes()

    return _read
