"""EPA National Emissions Inventory (NEI) 2023 for US sites, at facility and
county level, never gridded (US-NY brief, Stage 3; DATA_LICENCES.md "US
providers"). The evidence class is INVENTORY, not REPORTED: NEI combines
emissions that state, local and tribal agencies report with EPA's own
estimates and gap-filling ("augmentation"). Each facility row keeps its
basis, read from NEI's own "source data set list":

  * ``reported``: only state, local or tribal agency data sets;
  * ``EPA estimate``: only EPA data sets (e.g. "2023EPA_HAPAug-PMAug");
  * ``mixed``: both.

Sources (checked 3 Dec 2026), the 2023 NEI data summaries on
``gaftp.epa.gov/air/nei/2023/data_summaries/``:

  * ``eis_report_38234_2023NEI_facility_summary_21jul2026.zip``: emissions
    by facility and pollutant (point sources), with site latitude/longitude;
  * ``eis_report_38706_county_Sector_allpolls_28aug26.zip``: county totals
    by sector.

Both are national (~700 and ~600 MB unzipped). The New York rows are
streamed out once into small cached CSVs; the rest is never kept.

Quantities stay in NEI's unit (LB or TON, short tons), with kilograms
labelled "converted from". County totals are given for the criteria air
pollutants only (CAP), by sector, for the county or counties the site record
names.
"""
from __future__ import annotations

import csv
import gzip
import io
import math
import time
import zipfile
from collections import defaultdict
from pathlib import Path

from . import DEFAULT_CACHE
from .downloads import cached_file

BASE = "https://gaftp.epa.gov/air/nei/2023/data_summaries/"
FACILITY_ZIP = "eis_report_38234_2023NEI_facility_summary_21jul2026.zip"
COUNTY_ZIP = "eis_report_38706_county_Sector_allpolls_28aug26.zip"
YEAR = 2023
STATE = "NY"
BUFFER_M = 2000.0           # ASSUMED: as TRI and SPRI
M_PER_DEG_LAT = 111_320.0
TO_KG = {"LB": 0.45359237, "TON": 907.18474}
FAC_COLUMNS = ["pollutant_code", "pollutant", "type", "quantity", "unit", "quantity_kg", "basis"]
COUNTY_COLUMNS = ["sector", "pollutant_code", "pollutant", "quantity", "unit", "quantity_kg"]
CAVEAT = ("An inventory, not a measurement: NEI combines emissions reported by state, local and tribal agencies "
          "with EPA estimates. Each facility row says which. Point sources only for facilities; county totals add "
          "every other sector.")
ATTRIBUTION = "Air emissions: U.S. Environmental Protection Agency, 2023 National Emissions Inventory (public domain)"


def _num(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def basis(source_list: str) -> str:
    sets = [s.strip() for s in (source_list or "").replace(";", ",").split(",") if s.strip()]
    epa = [s for s in sets if "EPA" in s.upper()]
    if not sets:
        return "unknown"
    return "EPA estimate" if len(epa) == len(sets) else "reported" if not epa else "mixed"


def _rows(fh):
    """CSV rows after NEI's preamble, as dicts keyed by the lower-case header."""
    rdr = csv.reader(io.TextIOWrapper(fh, "utf-8", errors="replace"))
    for head in rdr:
        if len(head) > 5:
            break
    head = [h.strip().lower() for h in head]
    for r in rdr:
        yield dict(zip(head, r))


def extract_state(zip_path: Path, member_prefix: str, dest: Path, state: str = STATE) -> Path:
    """Stream one state's rows out of a national NEI zip into a gzipped CSV (cached)."""
    if dest.exists():
        return dest
    with zipfile.ZipFile(zip_path) as z:
        name = next(i.filename for i in z.infolist() if i.filename.startswith(member_prefix))
        with z.open(name) as fh, gzip.open(dest.with_suffix(".part"), "wt", newline="") as out:
            w = None
            for r in _rows(fh):
                if r.get("state") != state and r.get("postal abbreviation") != state:
                    continue
                if w is None:
                    w = csv.DictWriter(out, fieldnames=list(r))
                    w.writeheader()
                w.writerow(r)
    dest.with_suffix(".part").replace(dest)
    return dest


def load(cache_dir: Path = DEFAULT_CACHE, state: str = STATE) -> dict:
    cache = Path(cache_dir) / "nei"
    files = {}
    for kind, z, prefix in (("facility", FACILITY_ZIP, "emis_sum_fac"), ("county", COUNTY_ZIP, "esg_cty_sector")):
        rec = cached_file(BASE + z, cache / z, "EPA NEI", timeout=1800)
        dest = extract_state(cache / z, prefix, cache / f"nei{YEAR}_{kind}_{state}.csv.gz", state)
        files[kind] = {**rec, "extract": dest.name}
    with gzip.open(cache / files["facility"]["extract"], "rt") as fh:
        fac = list(csv.DictReader(fh))
    with gzip.open(cache / files["county"]["extract"], "rt") as fh:
        cty = list(csv.DictReader(fh))
    return {"files": files, "facility_rows": fac, "county_rows": cty}


def _place(bb: dict):
    mlon = M_PER_DEG_LAT * math.cos(math.radians((bb["min_lat"] + bb["max_lat"]) / 2))
    W, H = (bb["max_lon"] - bb["min_lon"]) * mlon, (bb["max_lat"] - bb["min_lat"]) * M_PER_DEG_LAT

    def place(lon: float, lat: float) -> dict:
        x, y = (lon - bb["min_lon"]) * mlon, (lat - bb["min_lat"]) * M_PER_DEG_LAT
        dx, dy = max(0.0, -x, x - W), max(0.0, -y, y - H)
        return {"lonlat": [round(lon, 6), round(lat, 6)], "app": [round(x, 1), round(y, 1)],
                "in_bbox": dx == 0 and dy == 0, "outside_m": round(math.hypot(dx, dy), 1),
                "bearing_deg": round(math.degrees(math.atan2(x - W / 2, y - H / 2)) % 360, 1)}
    return place


def section(bb: dict, counties: list[str], data: dict, buffer_m: float = BUFFER_M) -> dict:
    """The pollution.nei section: facilities within the buffer, and the named
    counties' CAP totals by sector."""
    place = _place(bb)
    facs, rows = {}, defaultdict(list)
    for r in data["facility_rows"]:
        lat, lon = _num(r.get("site latitude")), _num(r.get("site longitude"))
        if lat is None or lon is None:
            continue
        fid = r["eis facility id"]
        if fid not in facs:
            where = place(lon, lat)
            if where["outside_m"] > buffer_m:
                facs[fid] = None
                continue
            facs[fid] = {"eis_id": fid, "tri_id": r.get("tri facility id") or None, "name": r.get("site name"),
                         "company": r.get("company name"), "address": ", ".join(x for x in (r.get("address"), r.get("city")) if x),
                         "county": r.get("county"), "naics": r.get("primary naics code"),
                         "naics_desc": r.get("primary naics description"), "source_type": r.get("facility source type") or None,
                         **where, "location": {"method": "nei_site_coordinates", "label": "INVENTORY"}}
        if facs[fid] is None:
            continue
        q, unit = _num(r.get("total emissions")), (r.get("emissions uom") or "").upper()
        rows[fid].append([r.get("pollutant code"), r.get("pollutant desc"), r.get("pollutant type(s)"), q, unit,
                          round(q * TO_KG[unit], 4) if q is not None and unit in TO_KG else None,
                          basis(r.get("source data set list"))])
    facilities = []
    for fid, f in sorted(((k, v) for k, v in facs.items() if v), key=lambda kv: kv[0]):
        rs = sorted(rows[fid], key=lambda r: (r[2] or "", r[1] or ""))
        facilities.append({**f, "emissions": rs, "basis": sorted({r[6] for r in rs})})
    want = {c.strip().lower().removesuffix(" county") for c in counties}
    county = defaultdict(list)
    for r in data["county_rows"]:
        if (r.get("county") or "").lower() not in want or "CAP" not in (r.get("pollutant type(s)") or ""):
            continue
        q, unit = _num(r.get("total emissions")), (r.get("emissions uom") or "").upper()
        county[r["county"]].append([r.get("sector"), r.get("pollutant code"), r.get("pollutant desc"), q, unit,
                                    round(q * TO_KG[unit], 1) if q is not None and unit in TO_KG else None])
    by_basis = defaultdict(int)
    for f in facilities:
        for r in f["emissions"]:
            by_basis[r[6]] += 1
    return {
        "fetched": time.strftime("%Y-%m-%d"),
        "evidence": "INVENTORY",
        "year": YEAR,
        "files": data["files"],
        "buffer_m": buffer_m,
        "facility_columns": FAC_COLUMNS[:], "county_columns": COUNTY_COLUMNS[:],
        "facilities": facilities,
        "counties": {k: sorted(v, key=lambda r: (r[2] or "", r[0] or "")) for k, v in sorted(county.items())},
        "counts": {"in_bbox": sum(f["in_bbox"] for f in facilities), "in_buffer": sum(not f["in_bbox"] for f in facilities),
                   "rows_by_basis": dict(by_basis)},
        "gridded": False,
        "unit_conversions": {"quantity_kg": "converted from the NEI unit (LB x 0.45359237; TON, short ton, x 907.18474)"},
        "caveat": CAVEAT,
        "attribution": ATTRIBUTION,
        "labels": {"INVENTORY": ["facility position (NEI site coordinates)", "pollutant", "quantity",
                                 "basis (reported, EPA estimate, mixed)", "county totals by sector"],
                   "ASSUMED": [f"buffer: {buffer_m:g} m beyond the model edge"]},
    }


def fetch(site_props: dict, cache_dir: Path = DEFAULT_CACHE, data: dict | None = None) -> dict:
    j = site_props.get("jurisdiction") or {}
    counties = [c for c in (j.get("county"),) if c]
    return section(site_props["model_bbox"], counties, data or load(cache_dir))


if __name__ == "__main__":
    import json
    import sys
    from ..paths import data_dir
    p = json.loads((data_dir() / "sites" / f"{sys.argv[1]}.geojson").read_text())["properties"]
    sec = fetch(p)
    print(sec["counts"])
    for f in sec["facilities"]:
        nox = sum(r[5] or 0 for r in f["emissions"] if r[0] == "NOX")
        where = "IN" if f["in_bbox"] else "%.0f m" % f["outside_m"]
        print(f"  {where:>7} {f['name']} ({f['naics_desc']}); NOx {nox:.0f} kg; basis {f['basis']}")
    for c, rs in sec["counties"].items():
        print(c, "county:", len(rs), "CAP rows by sector")
