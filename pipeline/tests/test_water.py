"""Water supply catchments and SEPA surface water (docs/claude-code-prompt-water.md,
Stage 1): layer discovery, pagination, grid alignment, encodings. Offline."""
import json
import math
import urllib.parse
from pathlib import Path

import numpy as np
import pytest

from hyperscale_landscapes.providers import arcgis, surface_water as sw, water_supply as ws

FIX = Path(__file__).parent / "fixtures"
BB = dict(min_lat=55.7842, max_lat=55.79858, min_lon=-4.00105, max_lon=-3.94992)   # ravenscraig


def test_layer_table_is_discovered_from_the_recorded_layers_response():
    t = sw.discover_layers(json.loads((FIX / "sepa_flood_maps_layers.json").read_text()))
    assert {k: v["id"] for k, v in t.items()} == {"high": 3, "medium": 4, "low": 5, "medium_cc": 11}
    assert all(v["quantity"] == "extent" and v["geometry"] == "esriGeometryPolygon" for v in t.values())
    assert t["high"]["wording"] == "Each year this area has a 10% chance of flooding."
    assert t["medium_cc"]["scenario"].startswith("climate change, 50th percentile for 2070")
    assert t["low"]["scenario"] == "present day"
    # River and coastal layers are not surface water.
    assert not any("River" in v["name"] or "Coastal" in v["name"] for v in t.values())


def test_envelope_query_paginates_on_exceeded_transfer_limit(tmp_path):
    seen = []

    def fake(url):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        seen.append(q)
        off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        total = 5
        feats = [{"attributes": {"i": i}} for i in range(off, min(total, off + n))]
        return json.dumps({"features": feats, "exceededTransferLimit": off + n < total})

    c = arcgis.Client(tmp_path / "c.jsonl", "test", fetch=fake)
    feats, pages = c.query("https://example.invalid/L/0", (1, 2, 3, 4), page=2)
    assert [f["attributes"]["i"] for f in feats] == [0, 1, 2, 3, 4] and pages == 3
    assert seen[0]["geometryType"] == "esriGeometryEnvelope" and seen[0]["inSR"] == "27700"
    assert seen[0]["spatialRel"] == "esriSpatialRelIntersects"
    # Cached: a second run makes no requests.
    seen.clear()
    c2 = arcgis.Client(tmp_path / "c.jsonl", "test", fetch=fake)
    assert len(c2.query("https://example.invalid/L/0", (1, 2, 3, 4), page=2)[0]) == 5 and not seen


def test_arcgis_service_errors_are_not_cached(tmp_path):
    c = arcgis.Client(tmp_path / "c.jsonl", "test", fetch=lambda url: json.dumps({"error": {"code": 400}}))
    with pytest.raises(RuntimeError):
        c.get_json("https://example.invalid/x?f=json")
    assert not (tmp_path / "c.jsonl").exists()


def test_grid_is_aligned_to_the_model_area_in_bng():
    """A known BNG square lands on the right cells of the app-frame grid."""
    from shapely.geometry import box
    spec = sw.grid_spec(BB)
    E, N = sw.cell_centres_bng(BB, spec)
    # The cell at column 100, row 50 (row 0 north): build a 3x3-cell square round its centre.
    j, i = 50, 100
    e0, n0 = E[j, i], N[j, i]
    sq = box(e0 - 5.5, n0 - 5.5, e0 + 5.5, n0 + 5.5)
    m = sw.mask([sq], E, N)
    rows, cols = np.nonzero(m)
    assert set(rows) == {49, 50, 51} and set(cols) == {99, 100, 101}
    # Row 0 is north: northings fall down the grid, eastings rise along it.
    assert N[0, 0] > N[-1, 0] and E[0, -1] > E[0, 0]
    # The grid spans the bbox: the SW corner cell centre is half a cell in from the corner.
    to_xy, W, H = ws.app_frame(BB)
    assert spec["w"] * spec["dx_m"] == pytest.approx(W) and spec["h"] * spec["dy_m"] == pytest.approx(H)


def test_likelihood_bands_combine_and_round_trip_through_rle():
    a = np.zeros((4, 6), bool)
    low, med, high, cc = a.copy(), a.copy(), a.copy(), a.copy()
    low[:, :4] = True; med[:, :3] = True; high[:, :1] = True; cc[:, :5] = True
    g = sw.combine({"low": low, "medium": med, "high": high, "medium_cc": cc})
    assert list(g[0]) == [3 | 4, 2 | 4, 2 | 4, 1 | 4, 4, 0]
    runs = sw.rle_encode(g)
    assert runs[:6] == [7, 1, 6, 2, 5, 1] and sum(runs[1::2]) == g.size     # row-major
    assert (sw.rle_decode(runs, 6, 4) == g).all()
    with pytest.raises(ValueError):
        sw.rle_decode(runs, 6, 5)


def test_slab_edge_arrow_bearing():
    W, H = 3200, 1600
    assert ws.edge_point(W, H, 0) == pytest.approx((1600, 1600))
    assert ws.edge_point(W, H, 90) == pytest.approx((3200, 800))
    assert ws.edge_point(W, H, 180) == pytest.approx((1600, 0))
    x, y = ws.edge_point(W, H, 315)                 # NW: hits the north edge on a wide slab
    assert y == pytest.approx(1600) and x == pytest.approx(800)
    assert ws.bearing_deg(-1, 1) == pytest.approx(315) and ws.bearing_deg(0, -1) == pytest.approx(180)


def test_esri_rings_and_flat_ring_round_trip():
    # Esri: outer ring clockwise, hole anticlockwise.
    outer = [[0, 0], [0, 10], [10, 10], [10, 0], [0, 0]]
    hole = [[2, 2], [4, 2], [4, 4], [2, 4], [2, 2]]
    p = arcgis.esri_polygon([outer, hole])
    assert p.area == pytest.approx(96)
    flat = ws.flat_rings(p, 1)
    assert len(flat) == 1 and len(flat[0]) == 2 and len(flat[0][0]) == 8
    back = ws.from_flat_rings(json.loads(json.dumps(flat)))
    assert back.area == pytest.approx(96)
    # Quantisation: 0.1 m rounding moves area by well under a square metre.
    q = ws.flat_rings(arcgis.esri_polygon([[[0.04, 0], [0, 10.06], [10, 10], [10, 0.03], [0.04, 0]]]), 1)
    assert abs(ws.from_flat_rings(q).area - 100) < 1


def test_simplification_tolerance_bounds_the_error():
    from shapely.geometry import Polygon
    t = np.linspace(0, 2 * math.pi, 400, endpoint=False)
    circle = Polygon(np.column_stack([1000 * np.cos(t), 1000 * np.sin(t)]))
    s = circle.simplify(ws.FULL_TOLERANCE_M, preserve_topology=True)
    assert len(s.exterior.coords) < len(circle.exterior.coords) / 3
    assert circle.hausdorff_distance(s) <= ws.FULL_TOLERANCE_M + 1e-6


def test_bng_envelope_contains_the_bbox_and_its_margin():
    e = arcgis.bng_envelope(BB, 0)
    e2 = arcgis.bng_envelope(BB, 200)
    assert e2[0] == pytest.approx(e[0] - 200) and e2[3] == pytest.approx(e[3] + 200)
    assert 270_000 < e[0] < e[2] < 280_000 and 650_000 < e[1] < e[3] < 660_000   # Motherwell


def test_water_section_survives_json_encoding():
    spec = {"w": 6, "h": 4}
    g = np.arange(24, dtype=np.uint8).reshape(4, 6) % 8
    sec = {"surface_water": {"grid": {"format": "u8-rle", **spec, "data": sw.rle_encode(g)}},
           "supply_catchments": {"in_any": False, "catchments": [], "note": "Not within a Scottish Water public supply catchment."}}
    back = json.loads(json.dumps(sec, separators=(",", ":")))
    gg = back["surface_water"]["grid"]
    assert (sw.rle_decode(gg["data"], gg["w"], gg["h"]) == g).all()
    assert back["supply_catchments"]["note"].startswith("Not within")
