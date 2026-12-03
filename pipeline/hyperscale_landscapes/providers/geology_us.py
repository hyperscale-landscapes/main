"""US bedrock geology along a model's walls (US-NY brief, Stage 3;
DATA_LICENCES.md "US providers"). The US counterpart of the bedrock part of
providers/subsurface.py, with the same wall points and the same compact form
(a unit table, and per side an index into it).

Source (checked 3 Dec 2026): the USGS State Geologic Map Compilation (SGMC,
doi:10.5066/F7WH2N65), New York part, as a state shapefile:
``mrdata.usgs.gov/geology/state/shp/NY.zip`` (WGS84). For New York SGMC is
the NYS Museum's digital 1:250,000 bedrock map (1999; after Fisher and others,
1970, Map and Chart Series 15), which is the bedrock source the brief names,
here under a federal release. (The state page the brief cites,
``state.php?state=NY``, now returns 404; the shapefile is on the same site.)

Scale. BGS mapping in Scotland is 1:50,000; this is 1:250,000, and the USGS
says SGMC as a whole is "intended for use at approximately 1:1,000,000 scale
or smaller". On a 3.2 km model a contact can be hundreds of metres out. The
walls say so (``scale`` and ``caption``).

Surficial deposits (Cadwell and others, 1991; USGS GeMS compilation) are not
included: ScienceBase refused this network (403) on 3 Dec 2026. The walls
are bedrock only, and say so.
"""
from __future__ import annotations

import csv
import io
import time
import zipfile
from pathlib import Path

from . import DEFAULT_CACHE
from .downloads import cached_file
from .subsurface import SIDES, STEP_M, wall_points

URL = "https://mrdata.usgs.gov/geology/state/shp/{st}.zip"
PAGE = "https://mrdata.usgs.gov/geology/state/"
DOI = "https://doi.org/10.5066/F7WH2N65"
STATE = "NY"
UNIT_FIELDS = ("unit_link", "map_sym", "unit_name", "unit_age", "rocktype1", "rocktype2", "province", "unitdesc",
               "map_ref", "unit_ref")
SCALE = {"source_scale": "1:250,000", "intended_use": "about 1:1,000,000 or smaller (USGS, for SGMC as a whole)",
         "compare": "BGS 1:50,000 in Scotland"}
CAPTION = ("Bedrock from the NYS Museum 1:250,000 map (via USGS SGMC), five times coarser than the BGS 1:50,000 "
           "mapping on Scottish models: contacts can be hundreds of metres out at this size. Bedrock only: no "
           "surficial deposits yet.")
ATTRIBUTION = ("Bedrock geology: U.S. Geological Survey, State Geologic Map Compilation (doi:10.5066/F7WH2N65), "
               "New York from the NYS Museum / NYS Geological Survey 1:250,000 bedrock map (public domain)")


def load(cache_dir: Path = DEFAULT_CACHE, state: str = STATE) -> dict:
    """The state's SGMC polygons (shapely, lon/lat) with their unit records."""
    import shapefile
    from shapely.geometry import shape

    cache = Path(cache_dir) / "geology_us"
    rec = cached_file(URL.format(st=state), cache / f"sgmc_{state}.zip", "USGS SGMC")
    with zipfile.ZipFile(cache / f"sgmc_{state}.zip") as z:
        units = {r["unit_link"].strip(): r for r in
                 csv.DictReader(io.TextIOWrapper(z.open(f"{state}_units.csv"), "utf-8", errors="replace"))}
        refs = {r["ref_id"].strip(): r["reference"].strip() for r in
                csv.DictReader(io.TextIOWrapper(z.open(f"{state}_ref.csv"), "utf-8", errors="replace"))}
        sf = shapefile.Reader(shp=io.BytesIO(z.read(f"{state}_geol_poly.shp")),
                              dbf=io.BytesIO(z.read(f"{state}_geol_poly.dbf")),
                              shx=io.BytesIO(z.read(f"{state}_geol_poly.shx")))
        fields = [f[0] for f in sf.fields[1:]]
        polys = []
        for sr in sf.iterShapeRecords():
            a = dict(zip(fields, sr.record))
            link = str(a.get("UNIT_LINK") or a.get("unit_link") or "").strip()
            polys.append((shape(sr.shape.__geo_interface__), link))
    return {"file": {**rec, "page": PAGE, "doi": DOI}, "polys": polys, "units": units, "refs": refs}


def sample_walls(bb: dict, data: dict, step_m: float = STEP_M) -> dict:
    """Per side: metres along, the bedrock unit index at each point (-1 = none), and lon/lat."""
    from shapely import STRtree, points

    sides = wall_points(bb, step_m)
    geoms = [g for g, _ in data["polys"]]
    tree = STRtree(geoms)
    units, index = [], {}
    out = {}
    for s in SIDES:
        P = sides[s]
        idx = [-1] * len(P)
        pi, gi = tree.query(points([(p[0], p[1]) for p in P]), predicate="intersects")
        for i, g in sorted(zip(pi, gi)):
            if idx[i] != -1:
                continue                      # a point on a contact: the first polygon wins, deterministically
            link = data["polys"][g][1]
            if link not in index:
                u = data["units"].get(link, {})
                index[link] = len(units)
                units.append({"unit_link": link, **{k: (u.get(k) or "").strip() or None for k in UNIT_FIELDS[1:]},
                              "map_sym": (u.get("map_sym1") or u.get("orig_label") or "").strip() or None,
                              "layer": "bedrock"})
            idx[i] = index[link]
        out[s] = {"m": [round(p[2], 1) for p in P], "bedrock": idx,
                  "lonlat": [[round(p[0], 6), round(p[1], 6)] for p in P]}
    return {"step_m": step_m, "units": units, "sides": out}


def fetch(bb: dict, cache_dir: Path = DEFAULT_CACHE, data: dict | None = None, step_m: float = STEP_M) -> dict:
    data = data or load(cache_dir)
    walls = sample_walls(bb, data, step_m)
    sources = sorted({u["map_ref"] for u in walls["units"] if u.get("map_ref")} |
                     {u["unit_ref"] for u in walls["units"] if u.get("unit_ref")})
    return {
        "fetched": time.strftime("%Y-%m-%d"),
        "walls": walls,
        "layers": ["bedrock"],
        "not_included": {"superficial": "USGS GeMS compilation of Cadwell and others (1991): ScienceBase refused "
                                        "this network (403) on 3 Dec 2026"},
        "scale": SCALE, "caption": CAPTION,
        "sources": {"sgmc": data["file"], "map_references": {r: data["refs"].get(r) for r in sources}},
        "nonCommercial": False,
        "attribution": ATTRIBUTION,
        "labels": {"DATA": ["bedrock unit along the walls (1:250,000)"],
                   "ASSUMED": ["vertical projection of bedrock contacts"]},
    }


if __name__ == "__main__":
    import json
    import sys
    from ..paths import data_dir
    p = json.loads((data_dir() / "sites" / f"{sys.argv[1]}.geojson").read_text())["properties"]
    g = fetch(p["model_bbox"])
    for u in g["walls"]["units"]:
        print(f"  {u['map_sym']}: {u['unit_name']} ({u['unit_age']}; {u['rocktype1']})")
    for s in SIDES:
        print(s, "".join("." if i < 0 else chr(65 + i) for i in g["walls"]["sides"][s]["bedrock"]))
