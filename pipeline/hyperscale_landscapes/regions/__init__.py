"""Regions: what differs between places, in one table (US-NY brief, Stage 0b;
docs/us-port-audit.md).

The model frame is region-neutral (metres east and north of the bbox's SW
corner, from WGS84). What a region decides is everything around it: the
metric CRS used for work in metres (tree matching, canopy grids, pylon
bearings), which providers are asked for elevation, canopy and woodland,
and the locale, units and date format of captions.

``GB`` declares exactly what the code did before regions existed: every
UK bbox works in EPSG:27700, and Scotland asks the Scottish LiDAR first.
The Scottish parity tests and 3MF hashes are what prove that.

A site record names its region (``properties.region``, GB-SCT when absent);
a custom area takes its region from its bbox.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Region:
    code: str                                   # ISO 3166-2, e.g. "GB-SCT", "US-NY"
    name: str
    crs: Callable[[float, float], int]          # (lon, lat) -> EPSG code of the metric working CRS
    elevation: tuple[str, ...]                  # provider chain for prefer="auto", first that answers wins
    canopy_lidar: str | None                    # "srsp" (Scottish DSM - DTM) | None (fallback CHM only)
    woodland: tuple[str, ...]                   # tree-type sources after OSM trees
    locale: str
    date_format: str                            # strftime-style, for captions
    units: str                                  # "metric" | "us" (feet and acres first, metric in brackets)

    def working_crs(self, lon: float, lat: float) -> int:
        return self.crs(lon, lat)


def _utm_nad83_2011(lon: float, lat: float) -> int:
    """UTM on NAD83(2011): zone 17N west of 78°W, else 18N (New York's two zones)."""
    return 6346 if lon < -78.0 else 6347


def _utm_wgs84(lon: float, lat: float) -> int:
    zone = min(60, int((lon + 180) // 6) + 1)
    return (32600 if lat >= 0 else 32700) + zone


GB_SCT = Region("GB-SCT", "Scotland", lambda lon, lat: 27700, ("lidar", "copernicus", "srtm"), "srsp",
                ("nfi", "nwss"), "en-GB", "%-d %B %Y", "metric")
# The rest of the UK: the same CRS and captions; no Scottish LiDAR or woodland surveys.
GB = Region("GB", "United Kingdom", lambda lon, lat: 27700, ("copernicus", "srtm"), "srsp",
            ("nfi", "nwss"), "en-GB", "%-d %B %Y", "metric")
US_NY = Region("US-NY", "New York", _utm_nad83_2011, ("usgs3dep", "copernicus", "srtm"), None,
               (), "en-US", "%B %-d, %Y", "us")
GLOBAL = Region("GLOBAL", "elsewhere", _utm_wgs84, ("copernicus", "srtm"), None,
                (), "en-GB", "%-d %B %Y", "metric")

REGIONS = {r.code: r for r in (GB_SCT, GB, US_NY, GLOBAL)}
NY_BOX = (40.4, 45.1, -79.8, -71.8)            # min_lat, max_lat, min_lon, max_lon (generous)


def get(code: str | None) -> Region:
    """The region for a site record's code; None (no field) is Scotland."""
    if code is None:
        return GB_SCT
    try:
        return REGIONS[code]
    except KeyError:
        raise ValueError(f"unknown region {code!r}; known: {', '.join(REGIONS)}") from None


def for_bbox(bb) -> Region:
    """The region of a custom area, by its centre. Accepts a dict or a BBox."""
    from ..providers.elevation import _is_scotland_bbox, _is_uk_bbox
    from ..providers import BBox

    if isinstance(bb, dict):
        bb = BBox(bb["min_lat"], bb["max_lat"], bb["min_lon"], bb["max_lon"])
    if _is_scotland_bbox(bb):
        return GB_SCT
    if _is_uk_bbox(bb):
        return GB
    lat, lon = (bb.min_lat + bb.max_lat) / 2, (bb.min_lon + bb.max_lon) / 2
    if NY_BOX[0] <= lat <= NY_BOX[1] and NY_BOX[2] <= lon <= NY_BOX[3]:
        return US_NY
    return GLOBAL


def for_site(props: dict) -> Region:
    """A site record's region: its own field, else Scotland (the schema default)."""
    return get(props.get("region"))


def crs_for(bb) -> int:
    """The working CRS (EPSG code) at a bbox's centre."""
    r = for_bbox(bb)
    if isinstance(bb, dict):
        return r.working_crs((bb["min_lon"] + bb["max_lon"]) / 2, (bb["min_lat"] + bb["max_lat"]) / 2)
    return r.working_crs((bb.min_lon + bb.max_lon) / 2, (bb.min_lat + bb.max_lat) / 2)
