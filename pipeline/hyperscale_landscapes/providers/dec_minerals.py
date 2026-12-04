"""DEC Division of Mineral Resources: wells and mines round a New York model
(US-NY brief, Stage 3; DATA_LICENCES.md "US providers").

  * Oil, gas and other regulated wells (ECL Article 23: gas, oil, storage,
    solution salt, stratigraphic, geothermal, brine; since 1860),
    data.ny.gov ``szye-wmt3``;
  * orphaned and abandoned wells not plugged, ``vgue-bamz`` (DEC: locations
    "expected to be within 100 meters", not field verified);
  * mined land permits (Mined Land Reclamation Law, since 1974), ``va8e-9s3h``.

All three are DEC's regulatory records, so the evidence class is REGULATORY.

Private persons. Small wells and mines are often held by individuals, and a
well's name is usually the lease (the landowner's name). So well names are
never requested, and operator and permittee names are kept only when the
name is plainly an organisation (a company, a public body); otherwise the
field is withheld and the row says so.
"""
from __future__ import annotations

import math
import re
import time
from pathlib import Path

from . import DEFAULT_CACHE
from .socrata import _http_json, metadata, rows_in_box

WELLS, ORPHANED, MINES = "szye-wmt3", "vgue-bamz", "va8e-9s3h"
WELL_COLUMNS = ["api_well_number", "company_name", "well_type", "well_status", "status_date", "date_spudded",
                "date_well_completed", "date_well_plugged", "producing_formation", "objective_formation",
                "drilled_depth_ft", "true_vertical_depth_ft", "slant", "town", "county",
                "surface_latitude", "surface_longitude", "bottom_hole_latitude", "bottom_hole_longitude", "dec_database_link"]
ORPHAN_COLUMNS = ["api_well_number", "company_name", "well_status", "well_type_code", "town", "county",
                  "surface_latitude", "surface_longitude", "verified_location"]
MINE_COLUMNS = ["mine_id_number", "permittee_name", "mine_name", "status", "commodity", "facility_town",
                "facility_county", "acres_controlled", "acres_life_of_mine", "acres_affected", "acres_reclaimed",
                "initial_permit_date", "permit_end_date", "reclamationtype", "underground_mine", "latitude", "longitude"]
BUFFER_M = 2000.0           # ASSUMED: as the other US point sources
M_PER_DEG_LAT = 111_320.0
ORG = re.compile(r"\b(INC|INCORPORATED|LLC|L\.L\.C|LLP|LP|L\.P|CORP|CORPORATION|CO|COMPANY|LTD|LIMITED|PLC|"
                 r"ASSOC|ASSOCIATES|PARTNERS|PARTNERSHIP|ENTERPRISES|INDUSTRIES|ENERGY|GAS|OIL|PETROLEUM|"
                 r"RESOURCES|MINING|MATERIALS|AGGREGATES|SAND|GRAVEL|STONE|QUARRY|QUARRIES|SALT|CONSTRUCTION|"
                 r"CONTRACTING|EXCAVATING|TRUST|AUTHORITY|DEPT|DEPARTMENT|COUNTY|TOWN|CITY|VILLAGE|STATE|"
                 r"NYS|NYSDEC|DOT|UNIVERSITY|COLLEGE|SCHOOL|DISTRICT|CHURCH|COMMISSION|BOARD|AGENCY|UTILITY|"
                 r"UTILITIES|ELECTRIC|POWER|STORAGE|PIPELINE|TRANSMISSION|NATIONAL|FUEL|SUPPLY|SERVICES?)\b\.?",
                 re.I)
WITHHELD = "withheld: may be a private person"
ATTRIBUTION = ("Wells and mines: New York State Department of Environmental Conservation, Division of Mineral "
               "Resources")


def organisation(name: str | None) -> str | None:
    """The name if it is plainly an organisation, else None."""
    n = (name or "").strip()
    return n if n and ORG.search(n) else None


def _num(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _place(bb: dict):
    mlon = M_PER_DEG_LAT * math.cos(math.radians((bb["min_lat"] + bb["max_lat"]) / 2))
    W, H = (bb["max_lon"] - bb["min_lon"]) * mlon, (bb["max_lat"] - bb["min_lat"]) * M_PER_DEG_LAT

    def place(lon, lat):
        x, y = (lon - bb["min_lon"]) * mlon, (lat - bb["min_lat"]) * M_PER_DEG_LAT
        dx, dy = max(0.0, -x, x - W), max(0.0, -y, y - H)
        return {"lonlat": [round(lon, 6), round(lat, 6)], "app": [round(x, 1), round(y, 1)],
                "in_bbox": dx == 0 and dy == 0, "outside_m": round(math.hypot(dx, dy), 1),
                "bearing_deg": round(math.degrees(math.atan2(x - W / 2, y - H / 2)) % 360, 1)}
    return place


def _named(field: str, raw: str | None) -> dict:
    org = organisation(raw)
    return {field: org} if org or not (raw or "").strip() else {field: None, f"{field}_note": WITHHELD}


def _d(v):
    return (v or "")[:10] or None


def wells(bb, rows, buffer_m=BUFFER_M):
    place, out = _place(bb), []
    for r in rows:
        lat, lon = _num(r.get("surface_latitude")), _num(r.get("surface_longitude"))
        if lat is None or lon is None:
            continue
        p = place(lon, lat)
        if p["outside_m"] > buffer_m:
            continue
        bh = [_num(r.get("bottom_hole_longitude")), _num(r.get("bottom_hole_latitude"))]
        out.append({"api": r.get("api_well_number"), **_named("operator", r.get("company_name")),
                    "type": r.get("well_type"), "status": r.get("well_status"), "status_date": _d(r.get("status_date")),
                    "spudded": _d(r.get("date_spudded")), "completed": _d(r.get("date_well_completed")),
                    "plugged": _d(r.get("date_well_plugged")),
                    "formation": r.get("producing_formation") or r.get("objective_formation"),
                    # 0 means not recorded
                    "depth_ft": _num(r.get("true_vertical_depth_ft")) or _num(r.get("drilled_depth_ft")) or None,
                    "slant": r.get("slant"), "town": r.get("town"), "county": r.get("county"),
                    "bottom_hole": [round(bh[0], 6), round(bh[1], 6)] if None not in bh and bh != [lon, lat] else None,
                    "link": (r.get("dec_database_link") or {}).get("url") if isinstance(r.get("dec_database_link"), dict)
                    else r.get("dec_database_link"),
                    **p, "location": {"method": "dec_surface_coordinates", "label": "REGULATORY"}})
    return sorted(out, key=lambda w: (not w["in_bbox"], w["outside_m"], str(w["api"])))


def orphaned(bb, rows, buffer_m=BUFFER_M):
    place, out = _place(bb), []
    for r in rows:
        lat, lon = _num(r.get("surface_latitude")), _num(r.get("surface_longitude"))
        if lat is None or lon is None:
            continue
        p = place(lon, lat)
        if p["outside_m"] > buffer_m:
            continue
        out.append({"api": r.get("api_well_number"), **_named("operator", r.get("company_name")),
                    "status": r.get("well_status"), "type": r.get("well_type_code"), "town": r.get("town"),
                    "county": r.get("county"), "verified_location": r.get("verified_location"), **p,
                    "location": {"method": "dec_surface_coordinates", "label": "REGULATORY",
                                 "accuracy": "about 100 m (DEC: not field verified)"}})
    return sorted(out, key=lambda w: (not w["in_bbox"], w["outside_m"], str(w["api"])))


def mines(bb, rows, buffer_m=BUFFER_M):
    place, out = _place(bb), []
    for r in rows:
        lat, lon = _num(r.get("latitude")), _num(r.get("longitude"))
        if lat is None or lon is None:
            continue
        p = place(lon, lat)
        if p["outside_m"] > buffer_m:
            continue
        permittee = organisation(r.get("permittee_name"))
        out.append({"mine_id": r.get("mine_id_number"), **_named("permittee", r.get("permittee_name")),
                    # a mine is often named after its owner: named only when the permittee is an organisation
                    "name": (r.get("mine_name") or "").strip() or None if permittee else None,
                    "status": r.get("status"), "commodity": r.get("commodity"), "town": r.get("facility_town"),
                    "county": r.get("facility_county"),
                    "acres": {k: _num(r.get(f"acres_{k}")) for k in ("controlled", "life_of_mine", "affected", "reclaimed")},
                    "first_permit": _d(r.get("initial_permit_date")), "permit_end": _d(r.get("permit_end_date")),
                    "reclamation": r.get("reclamationtype"), "underground": (r.get("underground_mine") or "").upper() == "Y",
                    **p, "location": {"method": "dec_mine_coordinates", "label": "REGULATORY"}})
    return sorted(out, key=lambda m: (not m["in_bbox"], m["outside_m"], str(m["mine_id"])))


def fetch(bb: dict, cache_dir: Path = DEFAULT_CACHE, get_json=_http_json, buffer_m: float = BUFFER_M) -> dict:
    w = wells(bb, rows_in_box(WELLS, WELL_COLUMNS, bb, buffer_m, get_json=get_json), buffer_m)
    o = orphaned(bb, rows_in_box(ORPHANED, ORPHAN_COLUMNS, bb, buffer_m, get_json=get_json), buffer_m)
    m = mines(bb, rows_in_box(MINES, MINE_COLUMNS, bb, buffer_m, get_json=get_json), buffer_m)
    count = lambda xs: {"in_bbox": sum(x["in_bbox"] for x in xs), "in_buffer": sum(not x["in_bbox"] for x in xs)}  # noqa: E731
    return {
        "fetched": time.strftime("%Y-%m-%d"),
        "evidence": "REGULATORY",
        "sources": {k: metadata(d, get_json) for k, d in (("wells", WELLS), ("orphaned", ORPHANED), ("mines", MINES))},
        "buffer_m": buffer_m,
        "wells": w, "orphaned_wells": o, "mines": m,
        "counts": {"wells": count(w), "orphaned_wells": count(o), "mines": count(m)},
        "not_read": ["well names (usually the lease, i.e. the landowner)",
                     "operator and permittee names that are not plainly organisations"],
        "attribution": ATTRIBUTION,
        "labels": {"REGULATORY": ["well: type, status, dates, formation, depth, position",
                                  "mine: permit, status, commodity, acres, position"],
                   "ASSUMED": [f"buffer: {buffer_m:g} m beyond the model edge",
                               "organisation test on operator and permittee names (names it cannot place are withheld)"]},
    }


if __name__ == "__main__":
    import json
    import sys
    from ..paths import data_dir
    p = json.loads((data_dir() / "sites" / f"{sys.argv[1]}.geojson").read_text())["properties"]
    s = fetch(p["model_bbox"])
    print(s["counts"])
    for x in s["wells"][:10]:
        print(f"  well {x['api']} {x['type']} {x['status']} {x['operator'] or x.get('operator_note')} "
              f"{x['formation']} {x['depth_ft']} ft {'IN' if x['in_bbox'] else '%.0f m' % x['outside_m']}")
    for x in s["orphaned_wells"][:5]:
        print(f"  orphan {x['api']} {x['status']} {'IN' if x['in_bbox'] else '%.0f m' % x['outside_m']}")
    for x in s["mines"][:10]:
        print(f"  mine {x['mine_id']} {x['name']} / {x['permittee'] or x.get('permittee_note')} {x['commodity']} "
              f"{x['status']} {x['acres']['affected']} ac {'IN' if x['in_bbox'] else '%.0f m' % x['outside_m']}")
