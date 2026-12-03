"""DEC environmental remediation sites round a New York model (US-NY brief,
Stage 3; DATA_LICENCES.md "US providers"): State Superfund (HW), Brownfield
Cleanup (BCP), Environmental Restoration (ERP), Voluntary Cleanup (VCP) and
RCRA sites, with each site's class, contaminants and controls, and the
remediation site boundary where DEC has drawn one.

These are DEC's regulatory records (the Registry of Inactive Hazardous Waste
Disposal Sites and the programme databases), so the evidence class is
REGULATORY. A boundary is a programme boundary, labelled
"remediation site boundary"; it is context, never an application red line
(brief, 2c).

Sources (checked 3 Dec 2026):

  * records: data.ny.gov ``c6ci-rzpg`` (Environmental Remediation Sites,
    daily), one row per site, operable unit, control and contaminant;
    grouped here by programme number;
  * boundaries: DEC ``Remediation_Parcels`` FeatureServer (nightly, a subset
    of sites; stored in UTM 18N, EPSG:26918, statewide).

Private persons: the records carry owner, operator and disposal-party names
and addresses, which can be individuals. Those columns are never requested.
"""
from __future__ import annotations

import math
import time
from collections import defaultdict
from pathlib import Path

from . import DEFAULT_CACHE
from .arcgis import Client, esri_polygon, rings_of
from .socrata import _http_json, metadata, rows_in_box
from .water_supply import _polygonal, app_frame, flat_rings, lonlat_to_app

DATASET = "c6ci-rzpg"
BOUNDARIES = ("https://services6.arcgis.com/DZHaqZm9cxOD4CWM/ArcGIS/rest/services/"
              "Remediation_Parcels/FeatureServer/0")
COLUMNS = ["program_number", "program_type", "program_facility_name", "siteclass", "locality", "county",
           "latitude", "longitude", "control_type", "ou", "project_name", "project_completion_date",
           "waste_name", "contaminants"]
PROGRAMS = {"HW": "State Superfund", "BCP": "Brownfield Cleanup Program", "ERP": "Environmental Restoration Program",
            "VCP": "Voluntary Cleanup Program", "RCRA": "Resource Conservation and Recovery Act"}
# Registry classes 1-5 and programme status codes. To check against DEC's own
# glossary before release; a code not listed here is shown as given.
CLASSES = {"01": "causing or presenting an imminent danger", "02": "significant threat",
           "03": "does not presently constitute a significant threat",
           "04": "properly closed, requires continued management", "05": "properly closed, no further action",
           "A": "active", "C": "completed", "N": "no further action at this time", "P": "potential site"}
BUFFER_M = 2000.0           # ASSUMED: as TRI, NEI and EIA-860
CACHE_VERSION = "v1"
CLIP_TOLERANCE_M = 1.0
ATTRIBUTION = "Remediation sites: New York State Department of Environmental Conservation (credit requested by DEC)"
CAVEAT = ("DEC programme records and boundaries. A boundary is the remediation site boundary, not a development "
          "red line; DEC has drawn boundaries for a subset of sites only.")


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def group(rows: list[dict]) -> dict:
    sites = {}
    agg = defaultdict(lambda: defaultdict(set))
    for r in rows:
        pn = (r.get("program_number") or "").strip()
        if not pn:
            continue
        if pn not in sites:
            lat, lon = _num(r.get("latitude")), _num(r.get("longitude"))
            sites[pn] = {"program_number": pn, "program": r.get("program_type"),
                         "program_name": PROGRAMS.get(r.get("program_type") or "", r.get("program_type")),
                         "name": (r.get("program_facility_name") or "").strip(),
                         "class": r.get("siteclass"), "class_meaning": CLASSES.get((r.get("siteclass") or "").strip()),
                         "locality": r.get("locality"), "county": r.get("county"),
                         "lonlat": [lon, lat] if lat and lon else None}
        for k in ("contaminants", "waste_name", "control_type", "ou", "project_name"):
            if r.get(k):
                agg[pn][k].add(r[k].strip())
        if r.get("project_completion_date"):
            agg[pn]["completed"].add(r["project_completion_date"][:10])
    for pn, s in sites.items():
        a = agg[pn]
        s.update({"contaminants": sorted(a["contaminants"]), "wastes": sorted(a["waste_name"]),
                  "controls": sorted(a["control_type"]), "operable_units": sorted(a["ou"]),
                  "projects_completed": sorted(a["completed"])})
    return sites


def boundaries(bb: dict, client: Client) -> list[dict]:
    from shapely.geometry import box
    _, W, H = app_frame(bb)
    feats, _ = client.query(BOUNDARIES, (bb["min_lon"], bb["min_lat"], bb["max_lon"], bb["max_lat"]), in_sr=4326,
                            out_sr=4326, extra={"outFields": "SITECODE,SITENAME,PROGRAM,SITECLASS"})
    out = []
    for f in feats:
        g = esri_polygon(rings_of(f))
        if g.is_empty:
            continue
        clip = _polygonal(lonlat_to_app(g, bb).intersection(box(0, 0, W, H)))
        if clip.is_empty or clip.area < 1.0:
            continue
        a = f["attributes"]
        out.append({"program_number": (a.get("SITECODE") or "").strip(), "name": (a.get("SITENAME") or "").strip(),
                    "program": (a.get("PROGRAM") or "").strip(), "kind": "remediation site boundary",
                    "area_m2_in_model": round(clip.area),
                    "clip": flat_rings(_polygonal(clip.simplify(CLIP_TOLERANCE_M, preserve_topology=True)), 1)})
    return sorted(out, key=lambda b: b["program_number"])


def section(bb: dict, rows: list[dict], bounds: list[dict], meta: dict | None, buffer_m: float = BUFFER_M) -> dict:
    to_xy, W, H = app_frame(bb)
    out = []
    drawn = {b["program_number"] for b in bounds}
    for pn, s in sorted(group(rows).items()):
        if not s["lonlat"]:
            continue
        x, y = (float(v) for v in to_xy(*s["lonlat"]))
        dx, dy = max(0.0, -x, x - W), max(0.0, -y, y - H)
        d = (dx * dx + dy * dy) ** 0.5
        if d > buffer_m:
            continue
        out.append({**s, "lonlat": [round(s["lonlat"][0], 6), round(s["lonlat"][1], 6)], "app": [round(x, 1), round(y, 1)],
                    "in_bbox": d == 0, "outside_m": round(d, 1), "boundary": pn in drawn,
                    "bearing_deg": round(math.degrees(math.atan2(x - W / 2, y - H / 2)) % 360, 1),
                    "location": {"method": "dec_site_coordinates", "label": "REGULATORY"}})
    return {
        "fetched": time.strftime("%Y-%m-%d"),
        "evidence": "REGULATORY",
        "source": meta,
        "boundaries_service": BOUNDARIES,
        "buffer_m": buffer_m,
        "sites": out,
        "boundaries": bounds,
        "counts": {"in_bbox": sum(s["in_bbox"] for s in out), "in_buffer": sum(not s["in_bbox"] for s in out),
                   "boundaries": len(bounds)},
        "not_read": ["owner, operator and disposal-party names and addresses (may be private persons)"],
        "caveat": CAVEAT,
        "attribution": ATTRIBUTION,
        "labels": {"REGULATORY": ["site, programme, class, contaminants, controls", "remediation site boundary"],
                   "ASSUMED": [f"buffer: {buffer_m:g} m beyond the model edge"]},
    }


def fetch(bb: dict, cache_dir: Path = DEFAULT_CACHE, get_json=_http_json, transport=None) -> dict:
    client = Client(Path(cache_dir) / "dec" / f"remediation_{CACHE_VERSION}.jsonl", "DEC remediation", fetch=transport)
    rows = rows_in_box(DATASET, COLUMNS, bb, BUFFER_M, get_json=get_json)
    return section(bb, rows, boundaries(bb, client), metadata(DATASET, get_json))


if __name__ == "__main__":
    import json
    import sys
    from ..paths import data_dir
    p = json.loads((data_dir() / "sites" / f"{sys.argv[1]}.geojson").read_text())["properties"]
    s = fetch(p["model_bbox"])
    print(s["counts"])
    for x in s["sites"]:
        where = "IN" if x["in_bbox"] else "%.0f m" % x["outside_m"]
        print(f"  {where:>7} {x['program_number']} {x['program']} class {x['class']} {x['name']}"
              f"{' [boundary]' if x['boundary'] else ''}; {', '.join(x['contaminants'][:4])}")
