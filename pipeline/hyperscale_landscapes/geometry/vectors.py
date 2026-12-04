"""Screen-only vectors for the offline viewer's painted looks (Guthrie,
Anthropogenic and the rest): the same lists, in print millimetres, that
web/js/geom/model.js builds as `vectors`. Without them the viewer falls back
to the print's raised strips (the thick power-line and road slabs).

They never feed the print layers.
"""
from __future__ import annotations

import numpy as np

from .layers import POWER_AREA_KINDS, power_group

POINT_DISC_MM = 1.6     # web/js/geom/model.js MM.pointDisc


def _polygons(geom):
    """GeoJSON geometry -> list of polygons, each a list of rings (lon/lat)."""
    t = geom["type"]
    if t == "Polygon":
        return [geom["coordinates"]]
    if t == "MultiPolygon":
        return list(geom["coordinates"])
    if t == "GeometryCollection":
        return [p for g in geom["geometries"] for p in _polygons(g)]
    return []


def _lines(geom):
    t = geom["type"]
    if t == "LineString":
        return [geom["coordinates"]]
    if t == "MultiLineString":
        return list(geom["coordinates"])
    return [r for p in _polygons(geom) for r in p]


def screen_vectors(*, features, roads, waterways, water_polys, footprints,
                   project, to_mm, mm_per_m) -> dict:
    """``project``: lon/lat array -> world units; ``to_mm``: world -> print mm
    (x east, y north, from the model's south-west corner); ``footprints``:
    (world polygon, is_receptor) pairs."""
    def mm(coords):
        xy = to_mm(project(np.asarray(coords, dtype=float)[:, :2]))
        return [round(float(v), 2) for v in xy.ravel()]

    def mm_world(xy):
        return [round(float(v), 2) for v in to_mm(np.asarray(xy, dtype=float)).ravel()]

    def rings_of(geom):
        return [[mm(r) for r in rings] for rings in _polygons(geom)]

    v = {k: [] for k in ("roads", "rail", "railDisused", "powerLines", "residues", "woods",
                         "treeRows", "lakes", "waterways", "footprints", "powerAreas", "powerPoints")}
    for r in roads:
        if len(r["coords"]) >= 2:
            v["roads"].append({"k": r.get("type"), "p": mm(r["coords"])})
    for f in features:
        g, layer, kind = f["geometry"], f["layer"], f["kind"] or ""
        tags = f.get("tags") or {}
        if layer == "power":
            if kind in ("line", "minor_line") and g["type"] == "LineString":
                v["powerLines"].append({"k": kind, "p": mm(g["coordinates"])})
            if f["status"] != "existing":
                continue
            grp = power_group(kind)
            if g["type"] in ("Polygon", "MultiPolygon"):
                if kind in POWER_AREA_KINDS:
                    v["powerAreas"] += [{"rings": rings, "g": grp} for rings in rings_of(g)]
            elif g["type"] == "Point":
                x, y = mm([g["coordinates"]])
                try:
                    h = float(str(tags.get("height")).replace("m", "").strip())
                except ValueError:
                    h = None
                if kind in POWER_AREA_KINDS and not kind.startswith("generator"):
                    v["powerAreas"].append({"sq": [x, y, max(25 * mm_per_m, 2)], "g": grp})
                k = ("tower" if kind == "tower" else "pole" if kind == "pole"
                     else "wind" if kind.startswith("generator:wind") or tags.get("generator:source") == "wind"
                     else None)
                if k:
                    v["powerPoints"].append({"k": k, "x": x, "y": y, "h": h})
        elif layer == "rail" and g["type"] == "LineString":
            if kind in ("tram", "subway") or f["status"] == "proposed":
                continue
            v["railDisused" if f["status"] == "disused" else "rail"].append({"k": kind, "p": mm(g["coordinates"])})
        elif layer == "residues":
            if g["type"] == "Point":
                v["residues"].append({"disc": [*mm([g["coordinates"]]), POINT_DISC_MM]})
            elif g["type"] != "LineString":
                v["residues"] += [{"rings": rings} for rings in rings_of(g)]
        elif layer == "landcover" and kind in ("natural:wood", "landuse:forest") and g["type"] not in ("LineString", "Point"):
            v["woods"] += [{"rings": rings, "leaf": tags.get("leaf_type")} for rings in rings_of(g)]
        elif layer == "trees" and g["type"] == "LineString":
            v["treeRows"].append({"p": mm(g["coordinates"])})
    for w in water_polys:
        if len(w["coords"]) >= 4:
            v["lakes"].append({"rings": [mm(w["coords"])]})
    for w in waterways:
        if len(w["coords"]) >= 2:
            v["waterways"].append({"k": w.get("type"), "p": mm(w["coords"])})
    for poly, rec in footprints:
        polys = [poly] if poly.geom_type == "Polygon" else list(getattr(poly, "geoms", []))
        for p in polys:
            rings = [mm_world(np.asarray(p.exterior.coords)[:, :2])]
            rings += [mm_world(np.asarray(i.coords)[:, :2]) for i in p.interiors]
            v["footprints"].append({"rings": rings, "r": 1 if rec else 0})
    return v

