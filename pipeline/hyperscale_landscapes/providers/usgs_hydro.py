"""US hydrography for a site: streams, water bodies, catchments and where the
site drains to (US-NY brief, Stage 3; DATA_LICENCES.md "US providers").

USGS is mid-transition: NHD maintenance was retired in 2023 and the 3D
Hydrography Program (3DHP) is replacing NHD and NHDPlus HR. The brief says to
use 3DHP where it covers a site, NHDPlus HR otherwise, and to record which.
When checked (3 Dec 2026):

  * 3DHP (``usgs_3dhp_all``, refreshed 4 Sep 2026) serves flowlines and
    water bodies at all five NY sites, but every one of them carries
    ``workunitid = "NHD"``: NHD features carried into 3DHP, not new 3DHP
    collection. Each feature keeps that flag (``nhd_derived``).
  * 3DHP catchments (layer 80) are not yet populated anywhere near the sites,
    so catchments come from NHDPlus HR (layer 10, refreshed 2022). That
    service is slow (100 s, or a 504): a failure is recorded, not fatal.
  * Where the site drains to is traced through the Watershed Boundary
    Dataset (WBD, refreshed Oct 2026): the 12-digit hydrologic units (HU12)
    under the model, then ``tohuc`` downstream from the one at its centre.

Geometry is kept in the web app's frame (metres east and north of the bbox's
SW corner), clipped to the model, as for the Scottish water section.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np

from . import DEFAULT_CACHE
from .arcgis import Client, esri_polygon, rings_of
from .water_supply import _polygonal, app_frame, flat_rings, lonlat_to_app

HYDRO_3DHP = "https://3dhp.nationalmap.gov/arcgis/rest/services/usgs_3dhp_all/FeatureServer"
NHDPLUS_HR = "https://hydro.nationalmap.gov/arcgis/rest/services/NHDPlus_HR/MapServer"
WBD = "https://hydro.nationalmap.gov/arcgis/rest/services/wbd/MapServer"
FLOWLINE, WATERBODY, CATCHMENT_3DHP = f"{HYDRO_3DHP}/50", f"{HYDRO_3DHP}/60", f"{HYDRO_3DHP}/80"
CATCHMENT_HR = f"{NHDPLUS_HR}/10"
HU12 = f"{WBD}/6"
CACHE_VERSION = "v1"
CLIP_TOLERANCE_M = 2.0          # ASSUMED: simplification on the model
MAX_DOWNSTREAM = 60             # HU12 steps traced downstream (well past any lake or estuary in NY)
TERMINAL = {"OCEAN", "CLOSED BASIN", "CANADA", "MEXICO"}
ATTRIBUTION = ("Hydrography: U.S. Geological Survey, 3D Hydrography Program (3DHP; NHD-derived where marked), "
               "NHDPlus High Resolution and Watershed Boundary Dataset (public domain)")


def _client(cache_dir, transport=None, slow: bool = False) -> Client:
    """slow: the NHDPlus HR service, which takes minutes or times out; two long tries."""
    return Client(Path(cache_dir) / "water" / f"usgs_hydro_{CACHE_VERSION}.jsonl", "USGS hydrography",
                  fetch=transport, **({"attempts": 2, "timeout": 300} if slow else {}))


def _env(bb: dict) -> tuple[float, float, float, float]:
    return bb["min_lon"], bb["min_lat"], bb["max_lon"], bb["max_lat"]


def _lines(feature: dict):
    from shapely.geometry import LineString, MultiLineString
    paths = (feature.get("geometry") or {}).get("paths") or []
    parts = [LineString([p[:2] for p in path]) for path in paths if len(path) >= 2]
    return MultiLineString(parts) if len(parts) != 1 else parts[0]


def _flat_lines(geom, dp: int = 1) -> list[list[float]]:
    parts = [] if geom.is_empty else (list(geom.geoms) if hasattr(geom, "geoms") else [geom])
    return [[round(float(v), dp) for v in np.asarray(p.coords)[:, :2].ravel()]
            for p in parts if p.geom_type == "LineString" and len(p.coords) >= 2]


def flowlines(bb: dict, client: Client) -> list[dict]:
    from shapely.geometry import box
    _, W, H = app_frame(bb)
    slab = box(0, 0, W, H)
    feats, _ = client.query(FLOWLINE, _env(bb), in_sr=4326, out_sr=4326,
                            extra={"outFields": "id3dhp,gnisidlabel,featuretypelabel,streamorder,mainstemid,"
                                                "workunitid,featuredate", "returnZ": "false"})
    out = []
    for f in feats:
        g = lonlat_to_app(_lines(f), bb).intersection(slab)
        xy = _flat_lines(g)
        if not xy:
            continue
        a = f["attributes"]
        out.append({"id": a.get("id3dhp"), "name": a.get("gnisidlabel"), "type": a.get("featuretypelabel"),
                    "order": a.get("streamorder"), "mainstem": a.get("mainstemid"),
                    "nhd_derived": a.get("workunitid") == "NHD", "xy": xy})
    out.sort(key=lambda r: (-(r["order"] or 0), r["id"] or ""))
    return out


def _polys(bb: dict, client: Client, url: str, fields: str, sr_extra: dict | None = None):
    """Polygons over the model, clipped: [(attributes, clip, area_km2 of the whole)]."""
    from shapely.geometry import box
    _, W, H = app_frame(bb)
    slab = box(0, 0, W, H)
    feats, _ = client.query(url, _env(bb), in_sr=4326, out_sr=4326, extra={"outFields": fields, **(sr_extra or {})})
    out = []
    for f in feats:
        g = esri_polygon(rings_of(f))
        if g.is_empty:
            continue
        xy = lonlat_to_app(g, bb)
        clip = _polygonal(xy.intersection(slab))
        if clip.is_empty or clip.area < 1.0:
            continue
        out.append((f["attributes"], _polygonal(clip.simplify(CLIP_TOLERANCE_M, preserve_topology=True)), xy.area / 1e6, clip.area))
    return out


def waterbodies(bb: dict, client: Client) -> list[dict]:
    rows = _polys(bb, client, WATERBODY, "id3dhp,gnisidlabel,featuretypelabel,areasqkm,workunitid")
    out = [{"id": a.get("id3dhp"), "name": a.get("gnisidlabel"), "type": a.get("featuretypelabel"),
            "area_km2": a.get("areasqkm"), "nhd_derived": a.get("workunitid") == "NHD",
            "clip": flat_rings(c, 1)} for a, c, _, _ in rows]
    out.sort(key=lambda r: -(r["area_km2"] or 0))
    return out


def catchments(bb: dict, client: Client, slow_client: Client | None = None) -> dict:
    """3DHP catchments if the layer has any here; else NHDPlus HR. Never fatal."""
    _, W, H = app_frame(bb)
    for source, url, fields in (("3DHP", CATCHMENT_3DHP, "id3dhp,areasqkm"),
                                ("NHDPlus HR", CATCHMENT_HR, "nhdplusid,areasqkm")):
        try:
            rows = _polys(bb, client if source == "3DHP" else (slow_client or client), url, fields)
        except RuntimeError as e:
            if source == "3DHP":
                continue
            return {"source": source, "service": url, "items": [], "error": str(e)[:200]}
        if rows:
            items = [{"id": str(a.get("id3dhp") or a.get("nhdplusid")), "area_km2": a.get("areasqkm"),
                      "share_of_bbox": round(clip_area / (W * H), 4), "clip": flat_rings(c, 1)}
                     for a, c, _, clip_area in rows]
            items.sort(key=lambda r: -r["share_of_bbox"])
            return {"source": source, "service": url, "items": items}
    return {"source": None, "service": None, "items": []}


def watersheds(bb: dict, client: Client) -> dict:
    """The HU12s under the model, and the HU12 route downstream from the one
    at its centre, by WBD ``tohuc``."""
    import urllib.parse
    _, W, H = app_frame(bb)
    rows = _polys(bb, client, HU12, "huc12,name,tohuc,states")
    units = sorted(({"huc12": a["huc12"], "name": a["name"], "tohuc": a.get("tohuc"),
                     "share_of_bbox": round(clip_area / (W * H), 4)} for a, _, _, clip_area in rows),
                   key=lambda u: -u["share_of_bbox"])
    # the unit at the centre of the model
    cx, cy = (bb["min_lon"] + bb["max_lon"]) / 2, (bb["min_lat"] + bb["max_lat"]) / 2
    q = {"f": "json", "where": "1=1", "geometry": f"{cx:.6f},{cy:.6f}", "geometryType": "esriGeometryPoint",
         "inSR": 4326, "spatialRel": "esriSpatialRelIntersects", "outFields": "huc12,name,tohuc", "returnGeometry": "false"}
    hit = client.get_json(f"{HU12}/query?" + urllib.parse.urlencode(q)).get("features", [])
    route, seen, end = [], set(), None
    nxt = hit[0]["attributes"] if hit else None
    while nxt and len(route) < MAX_DOWNSTREAM:
        route.append({"huc12": nxt["huc12"], "name": nxt["name"]})
        seen.add(nxt["huc12"])
        to = (nxt.get("tohuc") or "").strip()
        if not to or to.upper() in TERMINAL or to in seen:
            end = to or None
            break
        q = {"f": "json", "where": f"huc12 = '{to}'", "outFields": "huc12,name,tohuc", "returnGeometry": "false"}
        got = client.get_json(f"{HU12}/query?" + urllib.parse.urlencode(q)).get("features", [])
        if not got:
            end = to
            break
        nxt = got[0]["attributes"]
    note = None
    if end and end.upper() not in TERMINAL:
        note = "the next unit downstream is not in the WBD (outside the US dataset); not named here"
    return {"hu12": units, "downstream": route, "ends_at": end, "ends_note": note,
            "truncated": len(route) >= MAX_DOWNSTREAM}


def fetch(bb: dict, cache_dir: Path = DEFAULT_CACHE, transport=None) -> dict:
    """The US water.hydrography section for a model bbox."""
    client = _client(cache_dir, transport)
    refreshed = {k: (client.get_json(u + "?f=json").get("copyrightText") or "").strip()
                 for k, u in (("3dhp", HYDRO_3DHP), ("nhdplus_hr", NHDPLUS_HR), ("wbd", WBD))}
    fl, wb = flowlines(bb, client), waterbodies(bb, client)
    feats = fl + wb
    return {
        "fetched": time.strftime("%Y-%m-%d"),
        "flowlines": fl,
        "waterbodies": wb,
        "catchments": catchments(bb, client, _client(cache_dir, transport, slow=True)),
        "watersheds": watersheds(bb, client),
        "provenance": {"streams_and_water": "3DHP" + (" (NHD-derived here)" if feats and all(f["nhd_derived"] for f in feats)
                                                       else ""),
                       "nhd_derived_features": sum(f["nhd_derived"] for f in feats), "features": len(feats),
                       "service_credits": refreshed},
        "frames": {"xy": "app frame metres (0.1 m)", "clip": "app frame metres (0.1 m)"},
        "tolerance_m": CLIP_TOLERANCE_M,
        "attribution": ATTRIBUTION,
        "labels": {"DATA": ["streams and water bodies", "catchments", "hydrologic units and their downstream links"],
                   "ASSUMED": [f"boundary simplification: {CLIP_TOLERANCE_M:g} m on the model"]},
    }


if __name__ == "__main__":
    import sys
    from ..paths import data_dir
    site = json.loads((data_dir() / "sites" / f"{sys.argv[1]}.geojson").read_text())
    r = fetch(site["properties"]["model_bbox"])
    print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in r.items()
                      if k not in ("catchments", "watersheds")}, indent=1))
    print("catchments:", r["catchments"]["source"], len(r["catchments"]["items"]), r["catchments"].get("error"))
    print("HU12:", [(u["huc12"], u["name"], u["share_of_bbox"]) for u in r["watersheds"]["hu12"]])
    print("drains to:", " -> ".join(u["name"] for u in r["watersheds"]["downstream"]), "| ends at", r["watersheds"]["ends_at"])
