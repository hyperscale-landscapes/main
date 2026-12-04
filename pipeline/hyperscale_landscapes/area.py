"""Site bundles for any area: the screen layers a curated site has (trees,
pylons and turbines, geology, water, pollution and the land round the
model), baked for a bbox that is not a curated site.

The bundle has the same format as data/sites/*.bundle.json.gz but is written
to the build's output folder, never to data/sites: an area is not added to
the curated list. A bundle already there for the same bbox is reused, since
the screen sections are slow to fetch (BGS, SEPA, Scottish Water, NAEI).
"""
from __future__ import annotations

import gzip
import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)


def area_site(bb: dict, name: str | None) -> dict:
    """A minimal site Feature: the section builders read only the model bbox."""
    return {"type": "Feature", "geometry": None,
            "properties": {"id": None, "name": name, "model_bbox": bb, "site_role": "area (not a curated site)"}}


def bundle_path(out_dir, bb: dict) -> Path:
    return Path(out_dir) / (f"area_{bb['min_lat']:.5f}_{bb['max_lat']:.5f}_"
                            f"{bb['min_lon']:.5f}_{bb['max_lon']:.5f}.bundle.json.gz")


def area_bundle(bb: dict, name: str | None, out_dir, force: bool = False) -> tuple[dict, Path]:
    """The area's bundle with every screen section, baked once and kept in out_dir."""
    from . import bake
    path = bundle_path(out_dir, bb)
    if path.exists() and not force:
        bundle = json.loads(gzip.decompress(path.read_bytes()))
        if bundle.get("bbox") == bb and bundle.get("schema") == bake.SCHEMA:
            log.info("Area bundle reused: %s", path)
            return bundle, path
    log.info("Baking the area's screen layers (trees, structures, geology, context, water, pollution)")
    bundle = bake.base_bundle(bb, None)
    bake.add_sections(bundle, area_site(bb, name), None)
    path.parent.mkdir(parents=True, exist_ok=True)
    # written directly: the 5 MB limit in bake._write is for the repository, and this file stays local
    path.write_bytes(gzip.compress(json.dumps(bundle, separators=(",", ":")).encode(), 9))
    return bundle, path
