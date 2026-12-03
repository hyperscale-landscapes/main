"""USGS 3DEP Seamless 1-m DEM (S1M): bare-earth terrain for US sites
(US-NY brief, Stage 3; DATA_LICENCES.md "US providers").

S1M is a seamless 1 m bare-earth DEM from 3DEP LiDAR, cut into 10 km tiles
on NAD83(2011) / Conus Albers (EPSG:6350) with NAVD88 heights (EPSG:5703),
as Cloud Optimized GeoTIFFs in the USGS bucket. Its coverage is still
"limited availability", so a tile index says which tiles exist and when each
was published:

    https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/S1M/
        FullExtentSpatialMetadata/S1M_Products.gpkg      (table "current")

The TNM Access products API (tnmaccess.nationalmap.gov) was failing for
every dataset when checked (3 Dec 2026), so the index is read directly.

Each tile is read through a window (HTTP range requests), never whole, then
averaged from 1 m onto a lat/lon grid covering the bbox exactly, as the
Scottish LiDAR is. Windows are cached as compressed .npz so a second build
(and the offline tests) need no network.
"""
from __future__ import annotations

import json
import logging
import math
import sqlite3
import time
import urllib.request
from pathlib import Path

import numpy as np

from . import BBox, DEFAULT_CACHE, USER_AGENT, require_online

log = logging.getLogger(__name__)

BASE = "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/S1M"
INDEX_URL = f"{BASE}/FullExtentSpatialMetadata/S1M_Products.gpkg"
DOI = "https://doi.org/10.5066/P13LJKFS"
TILE_M = 10_000.0
SRC_EPSG = 6350           # NAD83(2011) / Conus Albers; heights NAVD88 (EPSG:5703)
NODATA = -999999.0
PAD_M = 100.0             # edge support for the resampling
INDEX_MAX_AGE_DAYS = 30   # the index is republished as tiles are added


def _index(cache: Path, force: bool = False) -> Path:
    """The S1M tile index, cached; refreshed when older than INDEX_MAX_AGE_DAYS
    (if online)."""
    path = cache / "S1M_Products.gpkg"
    stale = path.exists() and (time.time() - path.stat().st_mtime) > INDEX_MAX_AGE_DAYS * 86400
    if path.exists() and not force and not stale:
        return path
    try:
        require_online("the USGS S1M tile index")
        req = urllib.request.Request(INDEX_URL, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=300) as r:
            tmp = path.with_suffix(".part")
            tmp.write_bytes(r.read())
            tmp.replace(path)
            (cache / "S1M_Products.json").write_text(json.dumps(
                {"url": INDEX_URL, "last_modified": r.headers.get("Last-Modified"),
                 "fetched": time.strftime("%Y-%m-%d")}))
    except Exception:
        if path.exists():       # a stale index still names the tiles it knew
            log.warning("S1M index not refreshed; using the cached copy")
            return path
        raise
    return path


def albers_bounds(bbox: BBox, pad_m: float = 0.0) -> tuple[float, float, float, float]:
    """Bounds in EPSG:6350 covering the bbox (all four corners), plus padding."""
    from pyproj import Transformer
    tr = Transformer.from_crs(4326, SRC_EPSG, always_xy=True)
    xs, ys = tr.transform([bbox.min_lon, bbox.min_lon, bbox.max_lon, bbox.max_lon],
                          [bbox.min_lat, bbox.max_lat, bbox.min_lat, bbox.max_lat])
    return min(xs) - pad_m, min(ys) - pad_m, max(xs) + pad_m, max(ys) + pad_m


def tiles(bbox: BBox, cache_dir: Path = DEFAULT_CACHE, pad_m: float = PAD_M) -> list[dict]:
    """The current S1M tiles that touch the bbox (plus padding), from the index."""
    cache = Path(cache_dir) / "usgs3dep"
    cache.mkdir(parents=True, exist_ok=True)
    x0, y0, x1, y1 = albers_bounds(bbox, pad_m)
    db = sqlite3.connect(_index(cache))
    try:
        rows = db.execute(
            "SELECT tile, x_nwcorner, y_nwcorner, pub_date, data_source_count, dataset_link FROM current "
            "WHERE x_nwcorner < ? AND x_nwcorner + ? > ? AND y_nwcorner > ? AND y_nwcorner - ? < ? ORDER BY tile",
            (x1, TILE_M, x0, y0, TILE_M, y1)).fetchall()
    finally:
        db.close()
    return [{"tile": t, "x_nw": x, "y_nw": y, "pub_date": d, "sources": n, "url": u} for t, x, y, d, n, u in rows]


def _window(tile: dict, bounds: tuple, cache: Path, force: bool = False):
    """The part of one tile inside bounds (EPSG:6350), as (array with NaN, x_west, y_north).
    Cached by tile, publication and bounds."""
    import rasterio
    from rasterio.windows import from_bounds

    x0, y0, x1, y1 = bounds
    # snap to the 1 m grid of the tile and clip to the tile
    wx0, wx1 = max(math.floor(x0), tile["x_nw"]), min(math.ceil(x1), tile["x_nw"] + TILE_M)
    wy0, wy1 = max(math.floor(y0), tile["y_nw"] - TILE_M), min(math.ceil(y1), tile["y_nw"])
    if wx1 <= wx0 or wy1 <= wy0:
        return None
    key = cache / f"{tile['tile']}_{tile['url'].rsplit('_', 1)[-1][:8]}_{wx0:.0f}_{wy0:.0f}_{wx1:.0f}_{wy1:.0f}.npz"
    if key.exists() and not force:
        z = np.load(key)
        return z["z"], wx0, wy1
    if tile["url"].startswith("http"):
        require_online(f"S1M tile {tile['tile']}")
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="3", GDAL_HTTP_RETRY_DELAY="2"):
        url = tile["url"]
        with rasterio.open(f"/vsicurl/{url}" if url.startswith("http") else url) as src:
            win = from_bounds(wx0, wy0, wx1, wy1, src.transform).round_offsets().round_lengths()
            a = src.read(1, window=win).astype(np.float32)
    a[(a == NODATA) | (a < -1000)] = np.nan
    np.savez_compressed(key, z=a)
    return a, wx0, wy1


def fetch_dem(bbox: BBox, cache_dir: Path = DEFAULT_CACHE, res_m: float = 2.0, force: bool = False):
    """S1M over the bbox on a lat/lon grid covering it exactly, averaged from
    1 m to ``res_m``. Returns (elev with NaN where S1M has no data, extent,
    list of tiles used with their publication dates)."""
    from rasterio.transform import from_origin
    from rasterio.warp import Resampling, reproject

    cache = Path(cache_dir) / "usgs3dep"
    cache.mkdir(parents=True, exist_ok=True)
    found = tiles(bbox, cache_dir)
    if not found:
        raise RuntimeError("no S1M tile covers this area")
    bounds = albers_bounds(bbox, PAD_M)

    mid_lat = (bbox.min_lat + bbox.max_lat) / 2
    res_lat = res_m / 111320.0
    res_lon = res_m / (111320.0 * math.cos(math.radians(mid_lat)))
    dst_h = max(2, int(math.ceil((bbox.max_lat - bbox.min_lat) / res_lat)))
    dst_w = max(2, int(math.ceil((bbox.max_lon - bbox.min_lon) / res_lon)))
    dst_transform = from_origin(bbox.min_lon, bbox.max_lat, (bbox.max_lon - bbox.min_lon) / dst_w,
                                (bbox.max_lat - bbox.min_lat) / dst_h)
    dst = np.full((dst_h, dst_w), np.nan, dtype=np.float32)
    used = []
    for t in found:
        w = _window(t, bounds, cache, force)
        if w is None:
            continue
        a, west, north = w
        if not np.isfinite(a).any():
            continue
        part = np.full_like(dst, np.nan)
        reproject(source=a, destination=part, src_transform=from_origin(west, north, 1.0, 1.0),
                  src_crs=f"EPSG:{SRC_EPSG}", dst_transform=dst_transform, dst_crs="EPSG:4326",
                  src_nodata=np.nan, dst_nodata=np.nan, resampling=Resampling.average)
        fill = np.isnan(dst) & np.isfinite(part)
        dst[fill] = part[fill]
        used.append({"tile": t["tile"], "pub_date": t["pub_date"]})
    if not used:
        raise RuntimeError("S1M tiles here hold no data")
    extent = {"north": bbox.max_lat, "south": bbox.min_lat, "west": bbox.min_lon, "east": bbox.max_lon}
    log.info("USGS 3DEP S1M: %s at %.1f m, range %.1f-%.1f m, tiles: %s", dst.shape, res_m,
             np.nanmin(dst), np.nanmax(dst), ", ".join(u["tile"] for u in used))
    return dst, extent, used
