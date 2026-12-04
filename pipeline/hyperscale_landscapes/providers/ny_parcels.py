"""New York State public tax parcels (US-NY brief, Stage 2c and Stage 3;
DATA_LICENCES.md "US providers"), for red lines drawn from "the tax parcels
named in the application". Fetching only: using a parcel as a red line waits
on JC's sign-off of the US legal basis (0c), and a parcel-based red line is
never captioned as an application boundary.

Source (checked 3 Dec 2026): NYS ITS Geospatial Services,
``nysgeohub.ny.gov/arcgis/rest/services/Parcels/NYS_Tax_Parcels_Public/FeatureServer``
(publication May 2026; layer 1 parcels, layer 0 the counties included). The
address in the brief (``gisservices.its.ny.gov``) now answers "Service ... not
started"; gis.ny.gov/parcels links to this one. Only counties that have
authorised public release are included (38, says the service): of the five
dev sites, Herkimer (Ilion) is not, and needs the county's own GIS.

No personal data. The layer carries owner names, mailing addresses and
house details (bedrooms, baths, value). Only the fields in ``FIELDS`` are ever
requested, so the rest are never fetched or cached, and ``clean`` drops
anything else a server returns regardless.
"""
from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path

from . import DEFAULT_CACHE, USER_AGENT, require_online
from .arcgis import Client, esri_polygon, rings_of
from .water_supply import _polygonal, flat_rings, lonlat_to_app

SERVICE = "https://nysgeohub.ny.gov/arcgis/rest/services/Parcels/NYS_Tax_Parcels_Public/FeatureServer"
PARCELS, FOOTPRINT = f"{SERVICE}/1", f"{SERVICE}/0"
FIELDS = ("COUNTY_NAME", "MUNI_NAME", "CITYTOWN_NAME", "SWIS", "PRINT_KEY", "SBL", "SWIS_PRINT_KEY_ID", "SWIS_SBL_ID",
          "PARCEL_ADDR", "PROP_CLASS", "ROLL_SECTION", "USED_AS_DESC", "OWNER_TYPE", "NYS_NAME", "ACRES",
          "CALC_ACRES", "ROLL_YR", "SPATIAL_YR")
CACHE_VERSION = "v1"
CLIP_TOLERANCE_M = 0.5
ATTRIBUTION = ("Tax parcels: contributing counties, NYS Office of Information Technology Services Geospatial "
               "Services and NYS Department of Taxation and Finance, Office of Real Property Tax Services")
CAPTION = "Tax parcels (county assessment records); not an application boundary."


def clean(attrs: dict) -> dict:
    return {k: attrs[k] for k in FIELDS if k in attrs}


def _net(url: str) -> str:
    require_online("NYS tax parcels")
    last = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=120) as r:
                text = r.read().decode("utf-8", "replace")
            if '"error"' in text[:200]:
                raise RuntimeError(text[:200])
            return text
        except Exception as e:      # noqa: BLE001 - retried, then raised
            last = e
            time.sleep(2 * 2 ** attempt)
    raise RuntimeError(f"NYS tax parcels: request failed: {last}")


def _scrubbed(fetch):
    """Responses with every parcel attribute outside FIELDS removed before they reach the cache."""
    def get(url: str) -> str:
        text = fetch(url)
        if not url.startswith(PARCELS):
            return text
        d = json.loads(text)
        for f in d.get("features", []):
            f["attributes"] = clean(f.get("attributes") or {})
        d.pop("fields", None)
        return json.dumps(d)
    return get


def _client(cache_dir, transport=None) -> Client:
    return Client(Path(cache_dir) / "parcels" / f"ny_parcels_{CACHE_VERSION}.jsonl", "NYS tax parcels",
                  fetch=_scrubbed(transport or _net))


def public_counties(client: Client) -> list[str]:
    import urllib.parse
    q = {"f": "json", "where": "1=1", "outFields": "NAME", "returnGeometry": "false", "orderByFields": "NAME"}
    return [f["attributes"]["NAME"] for f in client.get_json(f"{FOOTPRINT}/query?" + urllib.parse.urlencode(q))
            .get("features", [])]


def _features(bb: dict, feats: list[dict]) -> list[dict]:
    out = []
    for f in feats:
        g = esri_polygon(rings_of(f))
        if g.is_empty:
            continue
        xy = _polygonal(lonlat_to_app(g, bb))
        out.append({**clean(f["attributes"]), "kind": "tax parcel", "area_m2": round(xy.area),
                    "rings": flat_rings(_polygonal(xy.simplify(CLIP_TOLERANCE_M, preserve_topology=True)), 1)})
    return sorted(out, key=lambda p: str(p.get("SWIS_PRINT_KEY_ID") or p.get("PRINT_KEY")))


def by_keys(bb: dict, county: str, print_keys: list[str], client: Client) -> list[dict]:
    """The parcels with these print keys (e.g. "64.11-1-2") in a county, in the app frame of bb."""
    import urllib.parse
    if not print_keys:
        return []
    keys = ",".join("'" + k.replace("'", "''") + "'" for k in print_keys)
    q = {"f": "json", "where": f"COUNTY_NAME = '{county.replace(chr(39), chr(39) * 2)}' AND PRINT_KEY IN ({keys})",
         "outFields": ",".join(FIELDS), "returnGeometry": "true", "outSR": 4326}
    return _features(bb, client.get_json(f"{PARCELS}/query?" + urllib.parse.urlencode(q)).get("features", []))


def in_envelope(bb: dict, client: Client, envelope: tuple[float, float, float, float] | None = None) -> list[dict]:
    """Every parcel intersecting the envelope (lon/lat; default the model bbox)."""
    env = envelope or (bb["min_lon"], bb["min_lat"], bb["max_lon"], bb["max_lat"])
    feats, _ = client.query(PARCELS, env, in_sr=4326, out_sr=4326, extra={"outFields": ",".join(FIELDS)})
    return _features(bb, feats)


def fetch(site_props: dict, cache_dir: Path = DEFAULT_CACHE, transport=None, print_keys: list[str] | None = None) -> dict:
    """The parcels named for a site (print keys), or none; and whether the county is in the public set."""
    bb = site_props["model_bbox"]
    county = (site_props.get("jurisdiction") or {}).get("county", "")
    county = county.removesuffix(" County").strip()
    client = _client(cache_dir, transport)
    public = public_counties(client)
    included = county in public
    parcels = by_keys(bb, county, print_keys or [], client) if included else []
    return {
        "fetched": time.strftime("%Y-%m-%d"),
        "service": SERVICE,
        "county": county, "county_public": included,
        "note": None if included else f"{county} County has not authorised public release: use the county's own GIS",
        "requested": list(print_keys or []),
        "parcels": parcels,
        "missing": sorted(set(print_keys or []) - {p.get("PRINT_KEY") for p in parcels}) if included else [],
        "fields": list(FIELDS),
        "caption": CAPTION,
        "attribution": ATTRIBUTION,
        "labels": {"DATA": ["parcel boundary and identifiers (county assessment records)"]},
    }


if __name__ == "__main__":
    import sys
    from ..paths import data_dir
    p = json.loads((data_dir() / "sites" / f"{sys.argv[1]}.geojson").read_text())["properties"]
    r = fetch(p, print_keys=sys.argv[2:])
    print(r["county"], "public:", r["county_public"], r["note"] or "")
    for x in r["parcels"]:
        print(f"  {x.get('PRINT_KEY')} {x.get('PARCEL_ADDR')} class {x.get('PROP_CLASS')} {x.get('ACRES')} ac")
    if r["county_public"] and not sys.argv[2:]:
        env = in_envelope(p["model_bbox"], _client(DEFAULT_CACHE))
        print(f"  {len(env)} parcels intersect the model; e.g.", [(x.get("PRINT_KEY"), x.get("PROP_CLASS")) for x in env[:3]])
