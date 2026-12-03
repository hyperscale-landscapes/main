"""US land cover and tree canopy cover round a model, from NLCD at 30 m
(US-NY brief, Stage 3; DATA_LICENCES.md "US providers"). The US counterpart
of the woodland layers (NFI, NWSS), for tree typing and the land-cover
section; OSM trees are unchanged.

Both are classified from Landsat, so the evidence class is MODELLED: a pixel
says what the classifier made of 30 m of ground, not what a survey found.

Sources (checked 3 Dec 2026), all on MRLC's GeoServer (www.mrlc.gov), as WCS
2.0.1 GetCoverage in EPSG:5070 (CONUS Albers):

  * Land cover: **Annual NLCD Collection 1 v1.2** (USGS; doi:10.5066/P94UXNTS),
    annual 1985-2025, coverage ``Land-Cover-Native_conus_year_data``; the
    latest year is read from DescribeCoverage.
  * Tree canopy cover: **NLCD Tree Canopy Cover** (USDA Forest Service),
    coverage ``NLCD-Tree-Canopy-Native_conus_year_data``.

On 3 Dec 2026 both annual coverages answered DescribeCoverage but every
GetCoverage returned "Failed to read the coverage" (a server-side fault, any
year, any box). The same server's ``mrlc_download`` workspace still serves the
earlier products, so each layer falls back to them, and the section records
which was used:

  * ``NLCD_2021_Land_Cover_L48`` (NLCD 2021, the last of the legacy series);
  * ``nlcd_tcc_conus_2021_v2021-4`` (Tree Canopy Cover 2021, v2021-4).

The grid is sampled at 30 m on the web app's frame (metres east and north of
the bbox's SW corner), rows from south to north, nearest pixel.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

from . import DEFAULT_CACHE, USER_AGENT, require_online

GEOSERVER = "https://www.mrlc.gov/geoserver"
PAGE = "https://www.mrlc.gov/data-services-page"
CRS = "EPSG:5070"
PIXEL_M = 30.0
PAD_M = 90.0                    # read a little beyond the model so edge cells have a pixel
M_PER_DEG_LAT = 111_320.0
CACHE_VERSION = "v1"

# (label, workspace, coverage, year or None for "latest from DescribeCoverage")
SOURCES = {
    "land_cover": [
        ("Annual NLCD Collection 1 v1.2 (USGS), doi:10.5066/P94UXNTS",
         "mrlc_Land-Cover-Native_conus_year_data", "Land-Cover-Native_conus_year_data", None),
        ("NLCD 2021 Land Cover (USGS; legacy series)", "mrlc_download", "NLCD_2021_Land_Cover_L48", 2021),
    ],
    "tree_canopy": [
        ("NLCD Tree Canopy Cover, annual (USDA Forest Service)",
         "mrlc_NLCD-Tree-Canopy-Native_conus_year_data", "NLCD-Tree-Canopy-Native_conus_year_data", None),
        ("NLCD Tree Canopy Cover 2021 v2021-4 (USDA Forest Service)", "mrlc_download", "nlcd_tcc_conus_2021_v2021-4", 2021),
    ],
}

# NLCD legend (Anderson Level II, as modified for NLCD)
CLASSES = {
    11: "Open water", 12: "Perennial ice/snow",
    21: "Developed, open space", 22: "Developed, low intensity", 23: "Developed, medium intensity",
    24: "Developed, high intensity", 31: "Barren land",
    41: "Deciduous forest", 42: "Evergreen forest", 43: "Mixed forest",
    52: "Shrub/scrub", 71: "Grassland/herbaceous", 81: "Pasture/hay", 82: "Cultivated crops",
    90: "Woody wetlands", 95: "Emergent herbaceous wetlands",
}
FOREST = {41: "deciduous", 42: "evergreen", 43: "mixed"}
NODATA = {0, 250, 254, 255}
CAPTION = ("Land cover and tree canopy are 30 m classifications of Landsat imagery (NLCD): a cell is what the "
           "classifier made of 30 m of ground, not a survey.")
ATTRIBUTION = ("Land cover: U.S. Geological Survey, National Land Cover Database (NLCD); tree canopy cover: USDA "
               "Forest Service, NLCD Tree Canopy Cover; served by MRLC (public domain)")


def _http(url: str) -> tuple[bytes, str]:
    require_online("MRLC NLCD")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.read(), r.headers.get("Content-Type", "")


def albers_window(bb: dict, pad_m: float = PAD_M) -> tuple[float, float, float, float]:
    """The bbox in EPSG:5070, padded and snapped outwards to the 30 m pixel grid."""
    from pyproj import Transformer
    t = Transformer.from_crs("EPSG:4326", CRS, always_xy=True)
    lons = np.linspace(bb["min_lon"], bb["max_lon"], 9)
    lats = np.linspace(bb["min_lat"], bb["max_lat"], 9)
    LO, LA = np.meshgrid(lons, lats)
    xs, ys = t.transform(LO.ravel(), LA.ravel())
    # NLCD pixel edges sit on multiples of 30 m offset by 15 m (origin -2493045, 3310005)
    snap = lambda v, f: f((v - 15.0) / PIXEL_M) * PIXEL_M + 15.0   # noqa: E731
    return (snap(min(xs) - pad_m, math.floor), snap(min(ys) - pad_m, math.floor),
            snap(max(xs) + pad_m, math.ceil), snap(max(ys) + pad_m, math.ceil))


def latest_year(workspace: str, coverage: str, transport=_http) -> int:
    body, _ = transport(f"{GEOSERVER}/{workspace}/wcs?" + urllib.parse.urlencode(
        {"service": "WCS", "version": "2.0.1", "request": "DescribeCoverage", "coverageId": f"{workspace}__{coverage}"}))
    years = [int(y) for y in re.findall(r"<gml:timePosition>(\d{4})-", body.decode("utf-8", "replace"))]
    if not years:
        raise RuntimeError(f"{coverage}: no time positions in DescribeCoverage")
    return max(years)


def get_coverage_url(workspace: str, coverage: str, win, year: int | None) -> str:
    x0, y0, x1, y1 = win
    q = (f"{GEOSERVER}/{workspace}/wcs?service=WCS&version=2.0.1&request=GetCoverage"
         f"&coverageId={workspace}__{coverage}&format=image/geotiff"
         f"&subset=X({x0:.0f},{x1:.0f})&subset=Y({y0:.0f},{y1:.0f})")
    if year is not None:
        q += "&subset=time(" + urllib.parse.quote(f'"{year}-01-01T00:00:00.000Z"') + ")"
    return q


def fetch_layer(layer: str, bb: dict, cache_dir: Path = DEFAULT_CACHE, transport=_http) -> dict:
    """The first source in SOURCES[layer] that returns a GeoTIFF for the window.
    Returns {array, transform, source, year, url, tried}; the GeoTIFF is cached."""
    import rasterio
    win = albers_window(bb)
    cache = Path(cache_dir) / "nlcd"
    cache.mkdir(parents=True, exist_ok=True)
    tried = []
    for label, ws, cov, year in SOURCES[layer]:
        key = hashlib.sha1(f"{CACHE_VERSION}|{ws}|{cov}|{year}|{win}".encode()).hexdigest()[:16]
        tif, meta = cache / f"{layer}_{key}.tif", cache / f"{layer}_{key}.json"
        if not tif.exists():
            try:
                yr = year if year is not None else latest_year(ws, cov, transport)
                url = get_coverage_url(ws, cov, win, None if year is not None else yr)
                body, ctype = transport(url)
                if "tiff" not in ctype.lower() or body[:4] not in (b"II*\x00", b"MM\x00*"):
                    m = re.search(rb"ExceptionText>([^<]*)", body)
                    raise RuntimeError((m.group(1).decode("utf-8", "replace") if m else ctype) or "not a GeoTIFF")
            except Exception as e:      # noqa: BLE001 - recorded; the next source is tried
                tried.append({"source": label, "coverage": cov, "error": str(e)[:200]})
                continue
            tif.write_bytes(body)
            meta.write_text(json.dumps({"source": label, "coverage": cov, "year": yr, "url": url,
                                        "retrieved": time.strftime("%Y-%m-%d"), "bytes": len(body)}, indent=1))
        rec = json.loads(meta.read_text())
        with rasterio.open(tif) as r:
            return {"array": r.read(1), "transform": r.transform, **rec, "tried": tried}
    raise RuntimeError(f"NLCD {layer}: no source answered: {tried}")


def app_grid(bb: dict, cell_m: float = PIXEL_M):
    """Cell centres on the app frame: (lon, lat) arrays shaped (rows, cols), rows south to north."""
    mlon = M_PER_DEG_LAT * math.cos(math.radians((bb["min_lat"] + bb["max_lat"]) / 2))
    W, H = (bb["max_lon"] - bb["min_lon"]) * mlon, (bb["max_lat"] - bb["min_lat"]) * M_PER_DEG_LAT
    nx, ny = max(1, round(W / cell_m)), max(1, round(H / cell_m))
    xs, ys = (np.arange(nx) + 0.5) * W / nx, (np.arange(ny) + 0.5) * H / ny
    X, Y = np.meshgrid(xs, ys)
    return bb["min_lon"] + X / mlon, bb["min_lat"] + Y / M_PER_DEG_LAT, (W / nx, H / ny)


def sample(layer: dict, lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
    """Nearest pixel of a 5070 raster at each lon/lat; -1 outside it."""
    from pyproj import Transformer
    x, y = Transformer.from_crs("EPSG:4326", CRS, always_xy=True).transform(lon, lat)
    T = layer["transform"]                          # north-up, no rotation (WCS output)
    col = np.floor((np.asarray(x) - T.c) / T.a).astype(int)
    row = np.floor((np.asarray(y) - T.f) / T.e).astype(int)
    a = layer["array"]
    ok = (row >= 0) & (row < a.shape[0]) & (col >= 0) & (col < a.shape[1])
    out = np.full(lon.shape, -1, dtype=int)
    out[ok] = a[row[ok], col[ok]]
    return out


def section(bb: dict, lc: dict, tcc: dict | None) -> dict:
    lon, lat, (cw, ch) = app_grid(bb)
    cls = sample(lc, lon, lat)
    cls[np.isin(cls, list(NODATA))] = -1
    valid = cls >= 0
    n = int(valid.sum()) or 1
    codes, counts = np.unique(cls[valid], return_counts=True)
    shares = {int(c): round(int(k) / n, 4) for c, k in zip(codes, counts)}
    forest = {FOREST[c]: shares.get(c, 0.0) for c in FOREST}
    out = {
        "fetched": time.strftime("%Y-%m-%d"),
        "evidence": "MODELLED",
        "crs_source": CRS,
        "grid": {"cell_m": [round(cw, 2), round(ch, 2)], "rows": int(cls.shape[0]), "cols": int(cls.shape[1]),
                 "order": "row-major, rows south to north, app frame", "nodata": -1},
        "land_cover": {"source": lc["source"], "coverage": lc["coverage"], "year": lc["year"], "url": lc["url"],
                       "tried": lc["tried"], "classes": {str(c): CLASSES.get(c, "unknown") for c in sorted(shares)},
                       "shares": {str(c): s for c, s in sorted(shares.items())}, "forest": forest,
                       "cells": cls.ravel().tolist()},
        "caption": CAPTION,
        "attribution": ATTRIBUTION,
        "labels": {"MODELLED": ["land cover class (30 m, Landsat classification)", "tree canopy cover (30 m)"],
                   "ASSUMED": ["nearest 30 m pixel at each app cell centre"]},
    }
    if tcc is not None:
        pct = sample(tcc, lon, lat)
        pct[(pct < 0) | (pct > 100)] = -1
        ok = pct >= 0
        out["tree_canopy"] = {"source": tcc["source"], "coverage": tcc["coverage"], "year": tcc["year"],
                              "url": tcc["url"], "tried": tcc["tried"],
                              "mean_pct": round(float(pct[ok].mean()), 1) if ok.any() else None,
                              "cells": pct.ravel().tolist()}
    else:
        out["tree_canopy"] = None
    return out


def leaf_type(section_: dict, x: float, y: float) -> str | None:
    """'deciduous', 'evergreen' or 'mixed' at an app-frame point, if the cell is NLCD forest."""
    g = section_["grid"]
    c, r = int(x // g["cell_m"][0]), int(y // g["cell_m"][1])
    if not (0 <= r < g["rows"] and 0 <= c < g["cols"]):
        return None
    return FOREST.get(section_["land_cover"]["cells"][r * g["cols"] + c])


def fetch(bb: dict, cache_dir: Path = DEFAULT_CACHE, transport=_http) -> dict:
    lc = fetch_layer("land_cover", bb, cache_dir, transport)
    try:
        tcc = fetch_layer("tree_canopy", bb, cache_dir, transport)
    except RuntimeError:
        tcc = None
    return section(bb, lc, tcc)


if __name__ == "__main__":
    import sys
    from ..paths import data_dir
    p = json.loads((data_dir() / "sites" / f"{sys.argv[1]}.geojson").read_text())["properties"]
    s = fetch(p["model_bbox"])
    lc = s["land_cover"]
    print("land cover:", lc["source"], lc["year"], "| fell back from:", [t["source"] for t in lc["tried"]])
    for c, v in sorted(lc["shares"].items(), key=lambda kv: -kv[1]):
        print(f"  {v:6.1%} {c} {lc['classes'][c]}")
    tc = s["tree_canopy"]
    print("canopy:", tc and (tc["source"], tc["year"], tc["mean_pct"]))
