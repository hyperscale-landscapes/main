"""SEPA Surface Water & Small Watercourses flood map (v3.0) for a site
(docs/claude-code-prompt-water.md, Stage 1).

Service: SEPA ``Open/Flood_Maps/MapServer`` (checked 1 Dec 2026). Its layer
table is read from ``/layers?f=json`` on every run (``discover_layers``), not
hard-coded. The service publishes surface-water *extent* only, for four
cases: high (10-year), medium (200-year) and low (1000-year) likelihood, and
medium plus climate change (2070, RCP8.5, 50th percentile). It has no depth,
velocity or velocity-direction layers (every polygon is METRIC "Extent",
GRIDCODE 1); those are in SEPA's national geodatabases, which this project
does not download. They are recorded as unavailable.

Method: an envelope query (BNG, bbox plus QUERY_MARGIN_M), paginated, with
light server-side generalisation (SERVER_OFFSET_M, ASSUMED). The polygons
are then sampled at the centres of a grid that spans the model area exactly
in the app frame (row 0 north, ~CELL_M cells, ASSUMED), the frame the drape
canvas uses. One byte per cell:

    bits 0-1  highest present-day likelihood: 0 none, 1 low, 2 medium, 3 high
    bit  2    inside the medium + climate change extent

run-length coded as a flat [value, count, value, count, ...] list.

All extents are MODELLED. Every request is cached on disk; at most 4 are in
flight to SEPA.

    python -m hyperscale_landscapes.providers.surface_water ravenscraig
"""
from __future__ import annotations

import html
import json
import math
import re
import time
from pathlib import Path

import numpy as np

from . import DEFAULT_CACHE
from .arcgis import Client, bng_envelope, esri_polygon, rings_of, transformer
from .water_supply import app_frame

SERVICE = "https://map.sepa.org.uk/server/rest/services/Open/Flood_Maps/MapServer"
QUERY_MARGIN_M = 200.0
SERVER_OFFSET_M = 1.0         # ASSUMED: maxAllowableOffset, server-side generalisation
CELL_M = 4.0                  # ASSUMED: grid cell, the drape/LiDAR resolution
CACHE_VERSION = "v1"
LIKELIHOOD = {"low": 1, "medium": 2, "high": 3}
CC_BIT = 4
UNAVAILABLE = {
    "quantities": ["depth", "velocity", "velocity_direction"],
    "reason": ("Not published in SEPA's Open/Flood_Maps REST service (checked 1 Dec 2026); available only in the "
               "national geodatabases, which this project does not download."),
}


# ---------------------------------------------------------------- layer table

def discover_layers(layers_json: dict) -> dict[str, dict]:
    """Map case -> layer for the surface-water layers in a ``/layers?f=json``
    response. Cases: "high", "medium", "low", "medium_cc". Each value is
    {id, name, quantity, probability, scenario, geometry, wording}."""
    out = {}
    for l in layers_json.get("layers", []):
        name = l.get("name", "")
        if l.get("type") != "Feature Layer" or "surface water" not in name.lower():
            continue
        m = re.search(r"\b(High|Medium|Low)\b", name)
        if not m:
            continue
        prob = m.group(1).lower()
        future = name.lower().startswith("future")
        quantity = next((q for q in ("depth", "velocity", "direction") if q in name.lower()), "extent")
        renderer = ((l.get("drawingInfo") or {}).get("renderer") or {})
        desc = html.unescape(re.sub(r"<[^>]+>", " ", l.get("description") or ""))
        scen = re.search(r"climate scenario has been defined by the ([^.]+)", desc)
        case = prob + ("_cc" if future else "")
        if quantity != "extent":
            case += "_" + quantity
        out[case] = {"id": l["id"], "name": name, "quantity": quantity, "probability": prob,
                     "scenario": "climate change, " + scen.group(1).strip() if future and scen else
                                 ("climate change" if future else "present day"),
                     "geometry": l.get("geometryType"), "wording": renderer.get("label")}
    return out


# ---------------------------------------------------------------- grid

def grid_spec(bb: dict, cell_m: float = CELL_M) -> dict:
    _, W, H = app_frame(bb)
    w, h = max(1, round(W / cell_m)), max(1, round(H / cell_m))
    return {"w": w, "h": h, "dx_m": W / w, "dy_m": H / h, "W": W, "H": H}


def cell_centres_bng(bb: dict, spec: dict):
    """BNG easting/northing of every cell centre, shape (h, w); row 0 north."""
    from .water_supply import M_PER_DEG_LAT
    mlon = M_PER_DEG_LAT * math.cos(math.radians((bb["min_lat"] + bb["max_lat"]) / 2))
    x = (np.arange(spec["w"]) + 0.5) * spec["dx_m"]
    y = spec["H"] - (np.arange(spec["h"]) + 0.5) * spec["dy_m"]
    X, Y = np.meshgrid(x, y)
    lon, lat = bb["min_lon"] + X / mlon, bb["min_lat"] + Y / M_PER_DEG_LAT
    e, n = transformer(4326, 27700).transform(lon.ravel(), lat.ravel())
    return np.asarray(e).reshape(X.shape), np.asarray(n).reshape(X.shape)


def mask(polys: list, E: np.ndarray, N: np.ndarray) -> np.ndarray:
    """Cells whose centre lies inside any polygon."""
    import shapely
    from shapely.strtree import STRtree
    m = np.zeros(E.shape, bool)
    if not polys:
        return m
    tree = STRtree(polys)
    flat_e, flat_n, flat_m = E.ravel(), N.ravel(), m.ravel()
    pts = shapely.points(flat_e, flat_n)
    hit_pt, _ = tree.query(pts, predicate="within")
    flat_m[np.unique(hit_pt)] = True
    return m


def combine(masks: dict[str, np.ndarray]) -> np.ndarray:
    any_m = next(iter(masks.values()))
    g = np.zeros(any_m.shape, np.uint8)
    for case, lvl in (("low", 1), ("medium", 2), ("high", 3)):
        if case in masks:
            g[masks[case]] = np.maximum(g[masks[case]], lvl)
    if "medium_cc" in masks:
        g[masks["medium_cc"]] |= CC_BIT
    return g


def rle_encode(a: np.ndarray) -> list[int]:
    v = a.ravel()
    if v.size == 0:
        return []
    cut = np.flatnonzero(np.diff(v)) + 1
    starts = np.concatenate([[0], cut])
    counts = np.diff(np.concatenate([starts, [v.size]]))
    return [int(x) for pair in zip(v[starts], counts) for x in pair]


def rle_decode(runs: list[int], w: int, h: int) -> np.ndarray:
    vals, counts = np.asarray(runs[0::2], np.uint8), np.asarray(runs[1::2], np.int64)
    out = np.repeat(vals, counts)
    if out.size != w * h:
        raise ValueError(f"run lengths cover {out.size} cells, expected {w * h}")
    return out.reshape(h, w)


# ---------------------------------------------------------------- fetch

def _client(cache_dir) -> Client:
    return Client(Path(cache_dir) / "water" / f"sepa_flood_{CACHE_VERSION}.jsonl", "SEPA flood maps", max_in_flight=4)


def fetch(site: dict, cache_dir: Path = DEFAULT_CACHE) -> dict:
    """The water.surface_water section for one site (a data/sites/*.geojson Feature)."""
    bb = site["properties"]["model_bbox"]
    client = _client(cache_dir)
    svc = client.get_json(SERVICE + "?f=json")
    table = discover_layers(client.get_json(SERVICE + "/layers?f=json"))
    extents = {k: v for k, v in table.items() if v["quantity"] == "extent"}
    env = bng_envelope(bb, QUERY_MARGIN_M)
    spec = grid_spec(bb)
    E, N = cell_centres_bng(bb, spec)
    masks, layers = {}, {}
    for case, lyr in sorted(extents.items()):
        feats, pages = client.query(f"{SERVICE}/{lyr['id']}", env, extra={
            "outFields": "PROB,SCENARIO,VERSION,ISSUE_DATE", "geometryPrecision": 1,
            "maxAllowableOffset": SERVER_OFFSET_M})
        polys = [p for p in (esri_polygon(rings_of(f)) for f in feats) if not p.is_empty]
        masks[case] = mask(polys, E, N)
        a0 = feats[0]["attributes"] if feats else {}
        issued = a0.get("ISSUE_DATE")
        layers[case] = {**lyr, "method": "query", "features": len(feats), "pages": pages,
                        "version": a0.get("VERSION"), "scenario_field": a0.get("SCENARIO"),
                        "issue_date": time.strftime("%Y-%m-%d", time.gmtime(issued / 1000)) if issued else None,
                        "share_of_bbox": round(float(masks[case].mean()), 4)}
    grid = combine(masks) if masks else np.zeros((spec["h"], spec["w"]), np.uint8)
    year = time.strftime("%Y")
    sepa_copy = (svc.get("copyrightText") or f"© SEPA {year}; this SEPA product is licensed under the Open "
                 "Government Licence 3.0").strip()
    return {
        "fetched": time.strftime("%Y-%m-%d"),
        "map": "Surface Water and Small Watercourses Flood Map", "map_version": "v3.0",
        "service": SERVICE, "layers": layers, "unavailable": UNAVAILABLE,
        "grid": {"format": "u8-rle", "w": spec["w"], "h": spec["h"], "dx_m": round(spec["dx_m"], 4),
                 "dy_m": round(spec["dy_m"], 4), "frame": "app frame, spans the model area, row 0 north, cell centres",
                 "bits": {"likelihood": "bits 0-1: 0 none, 1 low, 2 medium, 3 high", "medium_cc": "bit 2"},
                 "data": rle_encode(grid)},
        "share_of_bbox": {"any": round(float((grid & 3 > 0).mean()), 4),
                          **{k: v["share_of_bbox"] for k, v in layers.items()}},
        "assumptions": {"cell_m": CELL_M, "server_offset_m": SERVER_OFFSET_M, "query_margin_m": QUERY_MARGIN_M,
                        "sampling": "a cell is in an extent if its centre is"},
        "attribution": f"{sepa_copy}. Contains OS data © Crown copyright and database right {year}",
        "licence": "OGL-UK-3.0, with OS terms",
        "caption": ("Modelled flood hazard from surface water and small watercourses (SEPA v3.0). "
                    "Not a prediction for any individual property."),
        "labels": {"MODELLED": ["surface-water extents: " + ", ".join(
                       f"{l['probability']}{' + climate change' if k.endswith('_cc') else ''} likelihood"
                       for k, l in sorted(layers.items()))],
                   "ASSUMED": [f"{CELL_M:g} m grid, sampled at cell centres",
                               f"{SERVER_OFFSET_M:g} m server-side generalisation"]},
    }


def _main(argv):
    from ..paths import data_dir
    sites = data_dir() / "sites"
    ids = [a for a in argv if not a.startswith("--")] or sorted(p.name[:-8] for p in sites.glob("*.geojson"))
    for sid in ids:
        t0 = time.time()
        s = fetch(json.loads((sites / f"{sid}.geojson").read_text()))
        print(sid, f"{time.time() - t0:.0f}s", s["share_of_bbox"],
              {k: (v["id"], v["features"], v["pages"], v["issue_date"]) for k, v in s["layers"].items()},
              len(json.dumps(s["grid"]["data"])), flush=True)


if __name__ == "__main__":
    import sys
    _main(sys.argv[1:])
