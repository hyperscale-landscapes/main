import os
import shutil
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"

# A ~650 m square at the western edge of Auchtertool, Fife: buildings, roads and
# water, small enough to keep the cached fixture data under 1 MB.
FIXTURE_BBOX = dict(min_lat=56.0960, max_lat=56.1020,
                    min_lon=-3.2660, max_lon=-3.2560)

# A ~500 m square in Kenwood, Albany, New York (US-NY brief, Stage 4): the
# region switch end to end (3DEP elevation, NY CRS), also under 1 MB.
US_FIXTURE_BBOX = dict(min_lat=42.6250, max_lat=42.6295,
                       min_lon=-73.7700, max_lon=-73.7640)


def _offline(name, tmp_path, monkeypatch):
    src = FIXTURES / name
    if not src.exists():
        pytest.skip(f"fixture cache {name} missing; run tests/make_fixtures.py")
    dst = tmp_path / name
    shutil.copytree(src, dst)
    monkeypatch.setenv("HYPERSCALE_OFFLINE", "1")
    monkeypatch.setenv("HYPERSCALE_CACHE", str(dst))
    return dst


@pytest.fixture
def offline_cache_us(tmp_path, monkeypatch):
    """The New York fixture cache, with the network forbidden."""
    return _offline("cache_us", tmp_path, monkeypatch)


@pytest.fixture
def offline_cache(tmp_path, monkeypatch):
    """A writable copy of the fixture cache, with the network forbidden."""
    src = FIXTURES / "cache"
    if not src.exists():
        pytest.skip("fixture cache missing; run tests/make_fixtures.py")
    dst = tmp_path / "cache"
    shutil.copytree(src, dst)
    monkeypatch.setenv("HYPERSCALE_OFFLINE", "1")
    monkeypatch.setenv("HYPERSCALE_CACHE", str(dst))
    return dst


def pytest_collection_modifyitems(config, items):
    if os.environ.get("HYPERSCALE_OFFLINE"):
        skip = pytest.mark.skip(reason="network test; HYPERSCALE_OFFLINE is set")
        for item in items:
            if "network" in item.keywords:
                item.add_marker(skip)
