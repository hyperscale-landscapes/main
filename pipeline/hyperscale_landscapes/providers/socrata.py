"""Reading a box of rows from a data.ny.gov (Socrata) dataset: the shared
plumbing of the New York State providers. Only the columns asked for are
requested, so fields that are never wanted (owner names, mailing addresses)
are never fetched or cached.
"""
from __future__ import annotations

import json
import math
import urllib.parse
import urllib.request

from . import USER_AGENT, require_online

BASE = "https://data.ny.gov"
M_PER_DEG_LAT = 111_320.0
PAGE = 5000


def _http_json(url: str):
    require_online("data.ny.gov")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=180) as r:
        return json.loads(r.read())


def padded(bb: dict, buffer_m: float) -> tuple[float, float, float, float]:
    """(north, west, south, east) of the bbox grown by buffer_m, for within_box."""
    dlat = buffer_m / M_PER_DEG_LAT
    dlon = buffer_m / (M_PER_DEG_LAT * math.cos(math.radians((bb["min_lat"] + bb["max_lat"]) / 2)))
    return bb["max_lat"] + dlat, bb["min_lon"] - dlon, bb["min_lat"] - dlat, bb["max_lon"] + dlon


def rows_in_box(dataset: str, columns: list[str], bb: dict, buffer_m: float, point_col: str = "georeference",
                get_json=_http_json) -> list[dict]:
    n, w, s, e = padded(bb, buffer_m)
    out, offset = [], 0
    while True:
        q = {"$select": ",".join(columns), "$where": f"within_box({point_col},{n:.6f},{w:.6f},{s:.6f},{e:.6f})",
             "$order": ":id", "$limit": PAGE, "$offset": offset}
        got = get_json(f"{BASE}/resource/{dataset}.json?" + urllib.parse.urlencode(q))
        out += got
        if len(got) < PAGE:
            return out
        offset += len(got)


def metadata(dataset: str, get_json=_http_json) -> dict:
    """The dataset's name, update time and stated licence and limitations, for the record."""
    d = get_json(f"{BASE}/api/views/{dataset}.json")
    lim = {}
    for group in (d.get("metadata") or {}).get("custom_fields", {}).values():
        lim.update({k: v for k, v in group.items() if k in ("Limitations", "Notes", "Posting Frequency")})
    return {"dataset": dataset, "name": d.get("name"), "page": f"{BASE}/d/{dataset}",
            "rows_updated": d.get("rowsUpdatedAt"), "licence": d.get("license") or None,
            "attribution": d.get("attribution"), **{k.lower().replace(" ", "_"): v for k, v in lim.items()}}
