"""EPA Toxics Release Inventory (TRI) facilities round a US model (US-NY
brief, Stage 3; DATA_LICENCES.md "US providers"). The US counterpart of
providers/spri.py, and the same evidence class: REPORTED.

TRI holds what facilities in listed industries REPORT each year for listed
chemicals: releases on site to air (fugitive and stack), water, underground
injection and land, and transfers off site. Two forms:

  * Form R: quantities by medium;
  * Form A: a certification that the reportable amount was at most
    5,000 lb, with no quantities. Kept and flagged, never read as zero.

A facility or chemical that is missing is not a zero: reporting depends on
industry, employees and chemical thresholds.

Source (checked 3 Dec 2026): the TRI Basic Data Files by year and state,
``data.epa.gov/efservice/downloads/tri/mv_tri_basic_download/<year>_<ST>/csv``.
2024 is the latest year (2025 returns 404). Each row carries the facility's
latitude and longitude, so no geocoding is needed. Quantities are kept in the
reported unit (pounds; grams for dioxins), with a kilogram figure labelled
"converted from". Individuals are not named: the basic file has no contact
fields, and none is read.

    python -m hyperscale_landscapes.providers.tri lysander
"""
from __future__ import annotations

import csv
import io
import math
import re
import time
from collections import defaultdict
from pathlib import Path

from . import DEFAULT_CACHE
from .downloads import cached_file

BASE = "https://data.epa.gov/efservice/downloads/tri/mv_tri_basic_download"
PAGE = "https://www.epa.gov/toxics-release-inventory-tri-program/tri-basic-data-files-calendar-years-1987-present"
YEARS = (2020, 2021, 2022, 2023, 2024)
STATE = "NY"
BUFFER_M = 2000.0           # ASSUMED: as SPRI, facilities this far beyond the model edge are kept
M_PER_DEG_LAT = 111_320.0   # as web/js/geo.js
TO_KG = {"Pounds": 0.45359237, "Grams": 0.001}
UNIT = {"Pounds": "lb", "Grams": "g"}
# TRI column (number stripped) -> medium. On-site releases, then transfers.
MEDIA = [("5.1 - FUGITIVE AIR", "Air (fugitive)"), ("5.2 - STACK AIR", "Air (stack)"), ("5.3 - WATER", "Water"),
         ("5.4 - UNDERGROUND", "Underground injection"), ("5.5.1 - LANDFILLS", "Land (landfill)"),
         ("5.5.2 - LAND TREATMENT", "Land (treatment)"), ("5.5.3 - SURFACE IMPNDMNT", "Land (surface impoundment)"),
         ("5.5.4 - OTHER DISPOSAL", "Land (other disposal)"),
         ("POTW - TOTAL TRANSFERS", "Transfer to sewage works (POTW)"),
         ("OFF-SITE RELEASE TOTAL", "Off-site release (transfer)")]
RELEASE_COLUMNS = ["year", "medium", "chemical", "form", "quantity", "unit", "quantity_kg"]
CAVEAT = ("Reported by the facility to the US EPA. Only listed industries above employee and chemical thresholds "
          "report; Form A filers certify at most 5,000 lb and give no quantities. A facility or chemical that is "
          "not listed is not a zero.")
ATTRIBUTION = "Toxics Release Inventory: U.S. Environmental Protection Agency, TRI Basic Data Files (public domain)"


def _key(h: str) -> str:
    """'51. 5.1 - FUGITIVE AIR' -> '5.1 - FUGITIVE AIR'."""
    return re.sub(r"^\d+\.\s*", "", h.strip())


def _num(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def parse(text: str, year: int) -> tuple[dict, list]:
    """One year's state file -> ({trifd: facility}, [release rows: trifd + RELEASE_COLUMNS])."""
    rdr = csv.reader(io.StringIO(text))
    head = [_key(h) for h in next(rdr)]
    facs, rows = {}, []
    for raw in rdr:
        if not raw:
            continue
        r = dict(zip(head, raw))
        fid = (r.get("TRIFD") or "").strip()
        if not fid:
            continue
        lat, lon = _num(r.get("LATITUDE")), _num(r.get("LONGITUDE"))
        facs[fid] = {"trifd": fid, "frs_id": (r.get("FRS ID") or "").strip() or None,
                     "name": (r.get("FACILITY NAME") or "").strip(),
                     "address": ", ".join(x for x in ((r.get("STREET ADDRESS") or "").strip(),
                                                       (r.get("CITY") or "").strip()) if x),
                     "county": (r.get("COUNTY") or "").strip(),
                     "parent_company": (r.get("PARENT CO NAME") or "").strip() or None,
                     "sector": (r.get("INDUSTRY SECTOR") or "").strip(),
                     "naics": (r.get("PRIMARY NAICS") or "").strip(),
                     "federal": (r.get("FEDERAL FACILITY") or "").strip().upper() == "YES",
                     "lonlat": [lon, lat] if lat is not None and lon is not None and lat != 0 else None,
                     "year": year}
        form = "A" if (r.get("FORM TYPE") or "").strip().upper() == "A" else "R"
        chem = (r.get("CHEMICAL") or "").strip()
        unit_src = (r.get("UNIT OF MEASURE") or "Pounds").strip()
        if form == "A":
            rows.append([fid, year, None, chem, "A", None, UNIT.get(unit_src, unit_src), None])
            continue
        for col, medium in MEDIA:
            q = _num(r.get(col))
            if not q:
                continue
            rows.append([fid, year, medium, chem, "R", q, UNIT.get(unit_src, unit_src),
                         round(q * TO_KG.get(unit_src, float("nan")), 6)])
    return facs, rows


def load_years(cache_dir: Path = DEFAULT_CACHE, years=YEARS, state: str = STATE) -> dict:
    out = {}
    for y in years:
        dest = Path(cache_dir) / "tri" / f"tri_{y}_{state}.csv"
        rec = cached_file(f"{BASE}/{y}_{state}/csv", dest, "EPA TRI")
        facs, rows = parse(dest.read_text(encoding="utf-8", errors="replace"), y)
        out[y] = {"file": {**rec, "page": PAGE}, "facilities": facs, "rows": rows}
    return out


def app_frame(bb: dict):
    mlon = M_PER_DEG_LAT * math.cos(math.radians((bb["min_lat"] + bb["max_lat"]) / 2))
    W, H = (bb["max_lon"] - bb["min_lon"]) * mlon, (bb["max_lat"] - bb["min_lat"]) * M_PER_DEG_LAT

    def place(lon: float, lat: float) -> dict:
        x, y = (lon - bb["min_lon"]) * mlon, (lat - bb["min_lat"]) * M_PER_DEG_LAT
        dx, dy = max(0.0, -x, x - W), max(0.0, -y, y - H)
        return {"lonlat": [round(lon, 6), round(lat, 6)], "app": [round(x, 1), round(y, 1)],
                "in_bbox": dx == 0 and dy == 0, "outside_m": round(math.hypot(dx, dy), 1),
                "bearing_deg": round(math.degrees(math.atan2(x - W / 2, y - H / 2)) % 360, 1)}
    return place, W, H


def section(bb: dict, years: dict, buffer_m: float = BUFFER_M) -> dict:
    """The pollution.tri section for a model bbox."""
    place, _, _ = app_frame(bb)
    latest, rows = {}, defaultdict(list)
    for y in sorted(years):
        for fid, f in years[y]["facilities"].items():
            latest[fid] = f if f.get("lonlat") or fid not in latest else {**f, "lonlat": latest[fid]["lonlat"]}
        for r in years[y]["rows"]:
            rows[r[0]].append(r[1:])
    facilities, forms = [], defaultdict(int)
    for fid in sorted(latest):
        f = latest[fid]
        if not f.get("lonlat"):
            continue
        where = place(*f["lonlat"])
        if where["outside_m"] > buffer_m:
            continue
        rs = sorted(rows.get(fid, []), key=lambda r: (r[0], r[1] or "", r[2]))
        for r in rs:
            forms[r[3]] += 1
        facilities.append({**{k: f[k] for k in ("trifd", "frs_id", "name", "address", "county", "parent_company",
                                                "sector", "naics", "federal")},
                           **where, "location": {"method": "tri_coordinates", "label": "REPORTED", "year": f["year"]},
                           "years_reported": sorted({r[0] for r in rs}), "releases": rs})
    return {
        "fetched": time.strftime("%Y-%m-%d"),
        "evidence": "REPORTED",
        "years": sorted(years), "latest_year": max(years),
        "files": {str(y): years[y]["file"] for y in sorted(years)},
        "buffer_m": buffer_m,
        "release_columns": RELEASE_COLUMNS[:],
        "facilities": facilities,
        "counts": {"in_bbox": sum(f["in_bbox"] for f in facilities),
                   "in_buffer": sum(not f["in_bbox"] for f in facilities), "rows_by_form": dict(forms)},
        "unit_conversions": {"quantity_kg": "converted from the reported unit (lb x 0.45359237; g x 0.001)"},
        "caveat": CAVEAT,
        "attribution": ATTRIBUTION,
        "labels": {"REPORTED": ["facility position (TRI coordinates)", "facility, parent company, sector",
                                "chemical", "medium", "year", "quantity", "form (R or A)"],
                   "ASSUMED": [f"buffer: {buffer_m:g} m beyond the model edge"]},
    }


def fetch(bb: dict, cache_dir: Path = DEFAULT_CACHE, years: dict | None = None) -> dict:
    return section(bb, years or load_years(cache_dir))


if __name__ == "__main__":
    import json
    import sys
    from ..paths import data_dir
    site = json.loads((data_dir() / "sites" / f"{sys.argv[1]}.geojson").read_text())
    sec = fetch(site["properties"]["model_bbox"])
    print(sec["counts"])
    for f in sec["facilities"]:
        air = sum(r[6] or 0 for r in f["releases"] if r[0] == sec["latest_year"] and (r[1] or "").startswith("Air"))
        where = "IN" if f["in_bbox"] else "%.0f m" % f["outside_m"]
        print(f"  {where:>7} {f['name']} ({f['sector']}); years {f['years_reported']}; "
              f"air {sec['latest_year']}: {air:.1f} kg")
