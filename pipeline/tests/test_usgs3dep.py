"""US-NY brief, Stage 3: USGS 3DEP Seamless 1-m DEM (S1M). A synthetic
S1M tile (a known plane in EPSG:6350) and tile index stand in for the bucket,
so the test runs offline: the index query, the windowed read and its cache,
the 1 m -> 2 m average onto a lat/lon grid, and elevation.fetch choosing S1M
for a New York bbox by region."""
import sqlite3

import numpy as np
import pytest
from pyproj import Transformer

from hyperscale_landscapes.providers import BBox, elevation, offline, usgs3dep

X0, Y0 = 1570000.0, 2410000.0           # NW corner of S1M_n2410e1570 (Lysander)
BOX = BBox(43.1830, 43.1868, -76.3540, -76.3484)   # ~450 x 420 m at Baldwinsville


def plane(x, y):
    return 100.0 + 0.01 * (x - X0) + 0.02 * (Y0 - y)


@pytest.fixture
def s1m(tmp_path, monkeypatch):
    import rasterio
    from rasterio.transform import from_origin
    monkeypatch.setenv("HYPERSCALE_OFFLINE", "1")
    cache = tmp_path / "usgs3dep"
    cache.mkdir()
    # a 3 km x 3 km piece of the tile is enough; the rest is nodata
    n = 3000
    x0, y0 = usgs3dep.albers_bounds(BOX, 0)[0] - 1000, usgs3dep.albers_bounds(BOX, 0)[3] + 1000
    x0, y0 = float(np.floor(x0)), float(np.ceil(y0))
    xs = x0 + np.arange(n) + 0.5
    ys = y0 - np.arange(n) - 0.5
    z = plane(xs[None, :], ys[:, None]).astype(np.float32)
    z[:5, :] = usgs3dep.NODATA                    # a strip of nodata at the top
    tif = tmp_path / "S1M_n2410e1570_20260727.tif"
    with rasterio.open(tif, "w", driver="GTiff", width=n, height=n, count=1, dtype="float32",
                       crs="EPSG:6350", transform=from_origin(x0, y0, 1, 1), nodata=usgs3dep.NODATA) as d:
        d.write(z, 1)
    db = sqlite3.connect(cache / "S1M_Products.gpkg")
    db.execute("CREATE TABLE current (tile TEXT, x_nwcorner REAL, y_nwcorner REAL, pub_date TEXT, "
               "data_source_count INT, dataset_link TEXT)")
    db.execute("INSERT INTO current VALUES (?,?,?,?,?,?)",
               ("S1M_n2410e1570", X0, Y0, "2026-07-28", 1, str(tif)))
    db.execute("INSERT INTO current VALUES (?,?,?,?,?,?)",   # a tile far away: must not be picked
               ("S1M_n2300e1370", 1370000.0, 2300000.0, "2026-05-20", 1, "https://example.invalid/x.tif"))
    db.commit(); db.close()
    return tmp_path


def test_index_finds_the_tile_under_the_bbox(s1m):
    t = usgs3dep.tiles(BOX, s1m)
    assert [r["tile"] for r in t] == ["S1M_n2410e1570"] and t[0]["pub_date"] == "2026-07-28"


def test_dem_is_the_tile_resampled_to_lat_lon(s1m):
    elev, ext, used = usgs3dep.fetch_dem(BOX, s1m)
    assert used == [{"tile": "S1M_n2410e1570", "pub_date": "2026-07-28"}]
    assert ext == {"north": BOX.max_lat, "south": BOX.min_lat, "west": BOX.min_lon, "east": BOX.max_lon}
    assert np.isfinite(elev).all()
    h, w = elev.shape
    assert 200 <= h <= 220 and 220 <= w <= 235            # ~2 m cells
    tr = Transformer.from_crs(4326, 6350, always_xy=True)
    for r, c in ((0, 0), (h // 2, w // 3), (h - 1, w - 1)):
        lat = BOX.max_lat - (r + 0.5) / h * (BOX.max_lat - BOX.min_lat)
        lon = BOX.min_lon + (c + 0.5) / w * (BOX.max_lon - BOX.min_lon)
        assert abs(elev[r, c] - plane(*tr.transform(lon, lat))) < 0.05
    # the window is cached: a second read needs neither the tile nor the network
    (s1m / "S1M_n2410e1570_20260727.tif").unlink()
    again, _, _ = usgs3dep.fetch_dem(BOX, s1m)
    assert np.array_equal(again, elev)


def test_elevation_chooses_s1m_for_new_york(s1m):
    assert offline()
    r = elevation.fetch(BOX, s1m)
    assert r.source == "usgs-3dep-s1m" and r.metadata["gap_fraction"] == 0
    assert r.metadata["vertical_datum"].startswith("NAVD88") and r.metadata["tiles"][0]["tile"] == "S1M_n2410e1570"
    assert elevation.fetch(BOX, s1m, prefer="survey").source == "usgs-3dep-s1m"


def test_no_tile_is_an_error_not_a_silent_fallback_when_asked_by_name(s1m):
    far = BBox(42.98, 42.99, -78.93, -78.92)           # Tonawanda: not in the synthetic index
    with pytest.raises(RuntimeError):
        usgs3dep.fetch_dem(far, s1m)
    with pytest.raises(RuntimeError):
        elevation.fetch(far, s1m, prefer="usgs3dep")


def test_survey_dem_is_refused_where_a_region_has_none(s1m):
    with pytest.raises(RuntimeError):
        elevation.fetch(BBox(59.9, 59.92, 10.7, 10.74), s1m, prefer="survey")
