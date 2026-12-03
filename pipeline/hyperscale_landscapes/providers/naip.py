"""NAIP aerial imagery for a US model, baked in the Python tier (US-NY brief,
Stage 3; DATA_LICENCES.md "US providers"). The brief: NAIP is public domain
and sub-metre, the first open sub-metre drape in the project; bake it into
bundles here and never have the browser hit NAIP hosts (signed URLs,
requester-pays buckets). Screen only: never part of a print file.

Source (checked 3 Dec 2026): the Microsoft Planetary Computer STAC collection
``naip`` (Cloud Optimized GeoTIFFs of the USDA FSA quarter-quads, 4 bands,
UTM/NAD83), one of the two endpoints the brief names; anonymous read with a
short-lived SAS token from ``/api/sas/v1/token/naip``. USDA's own image
service (``gis.apfo.usda.gov``) did not answer from here.

New York has a 2024 collection (0.6 m), later than the 2022 one the brief
mentions, but on 3 Dec 2026 it was only partly loaded (at Kenwood, 2 of the 4
quarter-quads). A drape mixing years would show seams and two seasons, so
the year used is the latest whose images cover the whole model; skipped years
are recorded with the reason.

The output is a north-up JPEG of RGB (NIR dropped) covering the model bbox
exactly, rows linear in latitude, as ``imageryCanvas`` in web/js/data/
imagery.js produces for the Scottish drape.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

import numpy as np

from . import DEFAULT_CACHE, USER_AGENT, require_online
from .downloads import sha256_of

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
TOKEN = "https://planetarycomputer.microsoft.com/api/sas/v1/token/naip"
PAGE = "https://planetarycomputer.microsoft.com/dataset/naip"
M_PER_DEG_LAT = 111_320.0
WIDTH_PX = 2048             # as the Scottish drape canvas
JPEG_QUALITY = 85
CACHE_VERSION = "v1"
ATTRIBUTION = ("Imagery: USDA Farm Service Agency, National Agriculture Imagery Program (NAIP), {year} "
               "(public domain), via Microsoft Planetary Computer")


def _http_json(url: str, body: dict | None = None) -> dict:
    require_online("NAIP (Planetary Computer)")
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"User-Agent": USER_AGENT, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def search(bb: dict, state: str = "ny", get_json=_http_json) -> list[dict]:
    body = {"collections": ["naip"], "bbox": [bb["min_lon"], bb["min_lat"], bb["max_lon"], bb["max_lat"]],
            "limit": 200, "query": {"naip:state": {"eq": state}}}
    return get_json(STAC, body).get("features", [])


def choose_year(bb: dict, items: list[dict]) -> tuple[int, list[dict], list[dict]]:
    """The latest year whose footprints cover the bbox: (year, items, skipped)."""
    from shapely.geometry import box, shape
    from shapely.ops import unary_union
    want = box(bb["min_lon"], bb["min_lat"], bb["max_lon"], bb["max_lat"])
    by_year = defaultdict(list)
    for f in items:
        by_year[int(f["properties"]["naip:year"])].append(f)
    skipped = []
    for y in sorted(by_year, reverse=True):
        cover = unary_union([shape(f["geometry"]) for f in by_year[y]])
        frac = cover.intersection(want).area / want.area
        if frac > 0.9999:
            return y, sorted(by_year[y], key=lambda f: f["id"]), skipped
        skipped.append({"year": y, "reason": f"covers {frac:.0%} of the model", "items": len(by_year[y])})
    raise RuntimeError(f"NAIP: no year covers the model: {skipped}")


def size_px(bb: dict, width_px: int = WIDTH_PX) -> tuple[int, int]:
    mlon = M_PER_DEG_LAT * math.cos(math.radians((bb["min_lat"] + bb["max_lat"]) / 2))
    W, H = (bb["max_lon"] - bb["min_lon"]) * mlon, (bb["max_lat"] - bb["min_lat"]) * M_PER_DEG_LAT
    return width_px, max(1, round(width_px * H / W))


def mosaic(bb: dict, hrefs: list[str], width_px: int = WIDTH_PX) -> np.ndarray:
    """RGB (h, w, 3) uint8 over the bbox, north up, linear in lon and lat."""
    import rasterio
    from rasterio.transform import from_bounds
    from rasterio.warp import Resampling, reproject
    w, h = size_px(bb, width_px)
    dst_t = from_bounds(bb["min_lon"], bb["min_lat"], bb["max_lon"], bb["max_lat"], w, h)
    out = np.zeros((3, h, w), dtype=np.uint8)
    for href in hrefs:
        with rasterio.open(href) as src:
            for b in range(3):
                tmp = np.zeros((h, w), dtype=np.uint8)
                reproject(rasterio.band(src, b + 1), tmp, dst_transform=dst_t, dst_crs="EPSG:4326",
                          src_nodata=0, dst_nodata=0, resampling=Resampling.average)
                fill = (out[b] == 0) & (tmp != 0)
                out[b][fill] = tmp[fill]
    return np.moveaxis(out, 0, -1)


def jpeg(rgb: np.ndarray, quality: int = JPEG_QUALITY) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray(rgb, "RGB").save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
    return buf.getvalue()


def bake(bb: dict, cache_dir: Path = DEFAULT_CACHE, width_px: int = WIDTH_PX, get_json=_http_json,
         state: str = "ny") -> dict:
    """The drape JPEG for a model bbox (cached) and its record."""
    cache = Path(cache_dir) / "naip"
    cache.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(f"{CACHE_VERSION}|{state}|{width_px}|{json.dumps(bb, sort_keys=True)}".encode()).hexdigest()[:16]
    jpg, meta = cache / f"naip_{key}.jpg", cache / f"naip_{key}.json"
    if jpg.exists() and meta.exists():
        return {**json.loads(meta.read_text()), "path": str(jpg)}
    year, items, skipped = choose_year(bb, search(bb, state, get_json))
    hrefs = [f["assets"]["image"]["href"] for f in items]
    if any(h.startswith("http") for h in hrefs):
        tok = get_json(TOKEN)["token"]
        hrefs = [h + "?" + tok if h.startswith("http") else h for h in hrefs]
    rgb = mosaic(bb, hrefs, width_px)
    body = jpeg(rgb)
    jpg.write_bytes(body)
    w, h = size_px(bb, width_px)
    mlon = M_PER_DEG_LAT * math.cos(math.radians((bb["min_lat"] + bb["max_lat"]) / 2))
    rec = {
        "fetched": time.strftime("%Y-%m-%d"),
        "source": "USDA FSA NAIP via Microsoft Planetary Computer (STAC collection naip)",
        "page": PAGE,
        "year": year,
        "items": [{"id": f["id"], "acquired": f["properties"].get("datetime", "")[:10],
                   "gsd_m": f["properties"].get("gsd")} for f in items],
        "skipped_years": skipped,
        "width_px": w, "height_px": h,
        "px_m": round((bb["max_lon"] - bb["min_lon"]) * mlon / w, 2),
        "bands": "RGB (NIR dropped)", "format": "image/jpeg", "quality": JPEG_QUALITY,
        "bytes": len(body), "sha256": sha256_of(jpg),
        "frame": "bbox, north up, rows linear in latitude",
        "nonCommercial": False,
        "screen_only": True,
        "attribution": ATTRIBUTION.format(year=year),
    }
    meta.write_text(json.dumps(rec, indent=1))
    return {**rec, "path": str(jpg)}


if __name__ == "__main__":
    import sys
    from ..paths import data_dir
    p = json.loads((data_dir() / "sites" / f"{sys.argv[1]}.geojson").read_text())["properties"]
    for wpx in (int(a) for a in (sys.argv[2:] or [WIDTH_PX])):
        r = bake(p["model_bbox"], width_px=wpx)
        print(f"{wpx}x{r['height_px']} px ({r['px_m']} m/px): {r['bytes'] / 1e6:.2f} MB, NAIP {r['year']}, "
              f"{len(r['items'])} images; skipped {r['skipped_years']}\n  {r['path']}")
