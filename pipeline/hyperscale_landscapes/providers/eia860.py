"""EIA-860 power plants round a US model: operable, proposed, retired and
cancelled generators (US-NY brief, Stage 3; DATA_LICENCES.md "US providers").

EIA-860 is the annual survey every US plant of 1 MW or more files with the
Energy Information Administration: plant location (latitude/longitude),
water source and grid voltage (Schedule 2), and each generator's technology,
fuel, capacity, status and dates (Schedule 3). The evidence class is
REPORTED: respondents report to EIA.

Sources (checked 3 Dec 2026):

  * ``www.eia.gov/electricity/data/eia860/xls/eia8602025.zip``, the final
    2025 data (released 10 Sep 2026; the 2026 early release is due June
    2027). Retired units of plants still reporting are in its "Retired and
    Canceled" sheet; cancelled proposals are kept and marked.
  * A plant retired whole drops out of EIA-860's plant schedule. The brief
    names the EIA-860M "Retired" tab (generators retired since 2002) for
    these: ``www.eia.gov/electricity/data/eia860m/xls/october_generator2026.xlsx``
    (released 24 Nov 2026). Plants found only there are added with their
    source marked. The former Cayuga (Milliken) coal plant at Lansing is one.

Private persons: the respondent ("utility") of a small plant can be an
individual, so utility names are not read. Plants are named by EIA's plant
name only.
"""
from __future__ import annotations

import math
import time
import zipfile
from collections import defaultdict
from pathlib import Path

from . import DEFAULT_CACHE
from .downloads import cached_file
from .xlsx import read_sheets

URL = "https://www.eia.gov/electricity/data/eia860/xls/eia8602025.zip"
PAGE = "https://www.eia.gov/electricity/data/eia860/"
URL_860M = "https://www.eia.gov/electricity/data/eia860m/xls/october_generator2026.xlsx"
PAGE_860M = "https://www.eia.gov/electricity/data/eia860m/"
YEAR = 2025
STATE = "NY"
BUFFER_M = 2000.0           # ASSUMED: as TRI, NEI and SPRI
M_PER_DEG_LAT = 111_320.0
SHEETS = {"Operable": "operable", "Proposed": "proposed", "Retired and Canceled": "retired or cancelled"}
GEN_COLUMNS = ["generator", "technology", "fuel", "nameplate_mw", "status", "group", "start_year", "end_year"]
ATTRIBUTION = ("Power plants: U.S. Energy Information Administration, Form EIA-860 (2025 final data) and EIA-860M "
               "(October 2026) (public domain)")


def _num(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _int(v):
    x = _num(v)
    return int(x) if x is not None else None


def _table(rows: list) -> list[dict]:
    """EIA sheets: a title row, then the header."""
    head = [str(h).strip() for h in rows[1]]
    return [dict(zip(head, r)) for r in rows[2:] if r]


def parse(plant_rows: list, gen_sheets: dict, state: str = STATE) -> dict:
    plants = {}
    for r in _table(plant_rows):
        if r.get("State") != state:
            continue
        lat, lon = _num(r.get("Latitude")), _num(r.get("Longitude"))
        plants[str(r["Plant Code"])] = {
            "plant_code": str(r["Plant Code"]), "name": str(r.get("Plant Name") or "").strip(),
            "county": r.get("County"), "sector": r.get("Sector Name"),
            "water_source": (str(r.get("Name of Water Source") or "").strip() or None),
            "grid_kv": [v for v in (_num(r.get("Grid Voltage (kV)")), _num(r.get("Grid Voltage 2 (kV)")),
                                    _num(r.get("Grid Voltage 3 (kV)"))) if v],
            "lonlat": [lon, lat] if lat is not None and lon is not None else None, "generators": [],
            "source": "EIA-860 2025"}
    for sheet, group in SHEETS.items():
        for r in _table(gen_sheets.get(sheet) or [[], []]):
            p = plants.get(str(r.get("Plant Code")))
            if r.get("State") != state or p is None:
                continue
            start = _int(r.get("Operating Year")) or _int(r.get("Effective Year")) or _int(r.get("Current Year"))
            end = _int(r.get("Retirement Year")) or _int(r.get("Planned Retirement Year"))
            status = str(r.get("Status") or "").strip()
            p["generators"].append([str(r.get("Generator ID")), r.get("Technology"), r.get("Energy Source 1"),
                                    _num(r.get("Nameplate Capacity (MW)")), status,
                                    "cancelled" if group != "operable" and status.upper().startswith("CN") else group,
                                    start, end])
    return plants


def add_retired_860m(plants: dict, retired_rows: list, state: str = STATE) -> int:
    """Plants in EIA-860M's Retired tab that EIA-860 no longer lists. Returns how many were added."""
    hdr = next(i for i, r in enumerate(retired_rows[:6]) if "Plant ID" in [str(x) for x in r])
    head = [str(h).strip() for h in retired_rows[hdr]]
    added = set()
    for r in (dict(zip(head, row)) for row in retired_rows[hdr + 1:] if row):
        code = str(r.get("Plant ID") or "").strip()
        if r.get("Plant State") != state or not code or (code in plants and code not in added):
            continue
        if code not in plants:
            lat, lon = _num(r.get("Latitude")), _num(r.get("Longitude"))
            plants[code] = {"plant_code": code, "name": str(r.get("Plant Name") or "").strip(), "county": r.get("County"),
                            "sector": r.get("Sector"), "water_source": None, "grid_kv": [],
                            "lonlat": [lon, lat] if lat is not None and lon is not None else None, "generators": [],
                            "source": "EIA-860M October 2026 (Retired)"}
            added.add(code)
        plants[code]["generators"].append([str(r.get("Generator ID")), r.get("Technology"), r.get("Energy Source Code"),
                                           _num(r.get("Nameplate Capacity (MW)")), "RE", "retired or cancelled",
                                           _int(r.get("Operating Year")), _int(r.get("Retirement Year"))])
    return len(added)


def load(cache_dir: Path = DEFAULT_CACHE, state: str = STATE) -> dict:
    cache = Path(cache_dir) / "eia860"
    rec = cached_file(URL, cache / "eia8602025.zip", "EIA-860")
    out = cache / "x"
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(cache / "eia8602025.zip") as z:
        for n in ("2___Plant_Y2025.xlsx", "3_1_Generator_Y2025.xlsx"):
            if not (out / n).exists():
                (out / n).write_bytes(z.read(n))
    plants = parse(read_sheets(out / "2___Plant_Y2025.xlsx")["Plant"], read_sheets(out / "3_1_Generator_Y2025.xlsx"), state)
    rec_m = cached_file(URL_860M, cache / "october_generator2026.xlsx", "EIA-860M")
    n = add_retired_860m(plants, read_sheets(cache / "october_generator2026.xlsx")["Retired"], state)
    return {"file": {**rec, "page": PAGE}, "file_860m": {**rec_m, "page": PAGE_860M, "plants_added": n},
            "plants": plants}


def section(bb: dict, data: dict, buffer_m: float = BUFFER_M) -> dict:
    mlon = M_PER_DEG_LAT * math.cos(math.radians((bb["min_lat"] + bb["max_lat"]) / 2))
    W, H = (bb["max_lon"] - bb["min_lon"]) * mlon, (bb["max_lat"] - bb["min_lat"]) * M_PER_DEG_LAT
    out = []
    for code in sorted(data["plants"], key=lambda c: int(c) if c.isdigit() else 0):
        p = data["plants"][code]
        if not p["lonlat"]:
            continue
        lon, lat = p["lonlat"]
        x, y = (lon - bb["min_lon"]) * mlon, (lat - bb["min_lat"]) * M_PER_DEG_LAT
        dx, dy = max(0.0, -x, x - W), max(0.0, -y, y - H)
        if math.hypot(dx, dy) > buffer_m:
            continue
        mw = defaultdict(float)
        for g in p["generators"]:
            mw[g[5]] += g[3] or 0
        out.append({**{k: p[k] for k in ("plant_code", "name", "county", "sector", "water_source", "grid_kv", "source")},
                    "lonlat": [round(lon, 6), round(lat, 6)], "app": [round(x, 1), round(y, 1)],
                    "in_bbox": dx == 0 and dy == 0, "outside_m": round(math.hypot(dx, dy), 1),
                    "location": {"method": "eia860_coordinates", "label": "REPORTED"},
                    "nameplate_mw": {k: round(v, 1) for k, v in sorted(mw.items())},
                    "generators": sorted(p["generators"], key=lambda g: (g[5], g[0]))})
    return {
        "fetched": time.strftime("%Y-%m-%d"),
        "evidence": "REPORTED",
        "year": YEAR, "file": data["file"], "file_860m": data.get("file_860m"),
        "buffer_m": buffer_m,
        "generator_columns": GEN_COLUMNS[:],
        "plants": out,
        "counts": {"in_bbox": sum(p["in_bbox"] for p in out), "in_buffer": sum(not p["in_bbox"] for p in out)},
        "attribution": ATTRIBUTION,
        "labels": {"REPORTED": ["plant position (EIA-860 coordinates)", "plant name, sector, water source, grid voltage",
                                "generator technology, fuel, nameplate capacity, status, years"],
                   "ASSUMED": [f"buffer: {buffer_m:g} m beyond the model edge"]},
    }


def fetch(bb: dict, cache_dir: Path = DEFAULT_CACHE, data: dict | None = None) -> dict:
    return section(bb, data or load(cache_dir))


if __name__ == "__main__":
    import json
    import sys
    from ..paths import data_dir
    p = json.loads((data_dir() / "sites" / f"{sys.argv[1]}.geojson").read_text())["properties"]
    sec = fetch(p["model_bbox"])
    print(sec["counts"])
    for pl in sec["plants"]:
        where = "IN" if pl["in_bbox"] else "%.0f m" % pl["outside_m"]
        retired = sorted({g[7] for g in pl["generators"] if g[5] == "retired or cancelled" and g[7]})
        print(f"  {where:>7} {pl['name']} ({pl['sector']}); MW {pl['nameplate_mw']}; water {pl['water_source']}; "
              f"kV {pl['grid_kv']}; retired {retired}")
