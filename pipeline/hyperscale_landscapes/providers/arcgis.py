"""Small shared client for public ArcGIS REST services (Scottish Water, SEPA):
an on-disk request cache, a cap on requests in flight, retries with backoff,
and envelope queries paginated on ``exceededTransferLimit``.

The cache is one JSON line per request ({"k": url, "v": text}), so a run that
stops part-way resumes where it left off (as providers/subsurface.py).
"""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

from . import USER_AGENT, require_online

_MISSING = object()


class RequestCache:
    """One JSON line per request: {"k": key, "v": value}. Thread-safe append."""

    def __init__(self, path: Path):
        self.path, self.lock, self.mem = Path(path), threading.Lock(), {}
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                try:
                    d = json.loads(line)
                    self.mem[d["k"]] = d["v"]
                except (ValueError, KeyError):
                    continue

    def get(self, key):
        return self.mem.get(key, _MISSING)

    def put(self, key, value):
        with self.lock:
            self.mem[key] = value
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a") as f:
                f.write(json.dumps({"k": key, "v": value}) + "\n")


class Client:
    """Cached, throttled GETs for one publisher."""

    def __init__(self, cache_path: Path, label: str, max_in_flight: int = 4, fetch=None,
                 attempts: int = 6, timeout: int = 120):
        self.cache, self.label = RequestCache(cache_path), label
        self.attempts, self.timeout = attempts, timeout
        self.sem = threading.BoundedSemaphore(max_in_flight)
        self._fetch_impl = fetch      # tests inject a fake transport

    def _fetch(self, url: str, timeout: int | None = None) -> str:
        if self._fetch_impl:
            return self._fetch_impl(url)
        require_online(self.label)
        timeout = timeout or self.timeout
        last = None
        for attempt in range(self.attempts):
            try:
                with self.sem, urllib.request.urlopen(
                        urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=timeout) as r:
                    text = r.read().decode("utf-8", "replace")
                d = json.loads(text)
                if isinstance(d, dict) and "error" in d:       # ArcGIS reports errors with HTTP 200
                    raise RuntimeError(f"service error: {d['error']}")
                return text
            except Exception as e:     # noqa: BLE001 - retried, then raised
                last = e
                time.sleep(min(60, 2 * 2 ** attempt))
        raise RuntimeError(f"{self.label} request failed after retries: {last}")

    def get_json(self, url: str) -> dict:
        v = self.cache.get(url)
        if v is _MISSING:
            v = self._fetch(url)
            d = json.loads(v)
            if isinstance(d, dict) and "error" in d:     # never cache a service error
                raise RuntimeError(f"{self.label} service error: {d['error']}")
            self.cache.put(url, v)
            return d
        return json.loads(v)

    def query(self, layer_url: str, envelope: tuple[float, float, float, float], in_sr: int = 27700,
              out_sr: int = 27700, extra: dict | None = None, page: int = 1000) -> tuple[list[dict], int]:
        """Every feature intersecting the envelope (xmin, ymin, xmax, ymax), as
        Esri JSON features. Paginates with resultOffset while the service says
        ``exceededTransferLimit``. Returns (features, pages fetched)."""
        feats, offset, pages = [], 0, 0
        while True:
            q = {"f": "json", "where": "1=1", "outFields": "*", "returnGeometry": "true",
                 "geometry": ",".join(f"{v:.1f}" if in_sr == 27700 else f"{v:.6f}" for v in envelope),
                 "geometryType": "esriGeometryEnvelope", "inSR": in_sr, "outSR": out_sr,
                 "spatialRel": "esriSpatialRelIntersects",
                 "resultOffset": offset, "resultRecordCount": page, **(extra or {})}
            d = self.get_json(layer_url.rstrip("/") + "/query?" + urllib.parse.urlencode(q))
            got = d.get("features", [])
            feats += got
            pages += 1
            if not d.get("exceededTransferLimit") or not got:
                return feats, pages
            offset += len(got)


def rings_of(feature: dict) -> list[list[list[float]]]:
    return (feature.get("geometry") or {}).get("rings") or []


def esri_polygon(rings):
    """Esri rings (outer rings clockwise, holes anticlockwise) as a shapely
    (Multi)Polygon. Rings are grouped by orientation and containment, which is
    what the Esri JSON polygon spec means."""
    from shapely.geometry import MultiPolygon, Polygon
    from shapely.geometry.polygon import LinearRing
    outers, holes = [], []
    for r in rings:
        if len(r) < 4:
            continue
        (holes if LinearRing(r).is_ccw else outers).append(r)
    polys = [Polygon(o) for o in outers]
    hole_lists = [[] for _ in polys]
    for h in holes:
        hp = Polygon(h)
        for i, p in enumerate(polys):
            if p.contains(hp.representative_point()):
                hole_lists[i].append(h)
                break
    out = [Polygon(p.exterior.coords, hl).buffer(0) for p, hl in zip(polys, hole_lists)]
    out = [g for g in out if not g.is_empty]
    if not out:
        return Polygon()
    parts = []
    for g in out:
        parts += list(g.geoms) if g.geom_type == "MultiPolygon" else [g]
    return parts[0] if len(parts) == 1 else MultiPolygon(parts)


# ---------------------------------------------------------------- British National Grid

_tf = {}


def transformer(src: int, dst: int):
    from pyproj import Transformer
    if (src, dst) not in _tf:
        _tf[(src, dst)] = Transformer.from_crs(src, dst, always_xy=True)
    return _tf[(src, dst)]


def bng_envelope(bb: dict, margin_m: float = 0.0) -> tuple[float, float, float, float]:
    """The BNG (EPSG:27700) envelope round a lat/lon bbox, plus a margin. The
    bbox edges are sampled, not only the corners, since they curve in BNG."""
    import numpy as np
    t = np.linspace(0, 1, 9)
    lon = np.concatenate([bb["min_lon"] + t * (bb["max_lon"] - bb["min_lon"])] * 2
                         + [np.full(9, bb["min_lon"]), np.full(9, bb["max_lon"])])
    lat = np.concatenate([np.full(9, bb["min_lat"]), np.full(9, bb["max_lat"])]
                         + [bb["min_lat"] + t * (bb["max_lat"] - bb["min_lat"])] * 2)
    e, n = transformer(4326, 27700).transform(lon, lat)
    return (float(e.min() - margin_m), float(n.min() - margin_m), float(e.max() + margin_m), float(n.max() + margin_m))
