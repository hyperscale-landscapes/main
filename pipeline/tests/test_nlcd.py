"""US-NY brief, Stage 3: NLCD land cover and tree canopy from MRLC's WCS, with
a fake transport serving synthetic GeoTIFFs: the source chain (Annual NLCD,
then the 2021 products, recorded), the 30 m app grid, shares and leaf type."""
import io

import numpy as np
import rasterio
from rasterio.transform import from_origin

from hyperscale_landscapes.providers import nlcd as N

BB = {"min_lat": 42.62111, "max_lat": 42.63549, "min_lon": -73.79153, "max_lon": -73.75247}


def tiff(win, fill):
    x0, y0, x1, y1 = win
    w, h = int((x1 - x0) / 30), int((y1 - y0) / 30)
    a = fill(w, h).astype("uint8")
    buf = io.BytesIO()
    with rasterio.MemoryFile() as m:
        with m.open(driver="GTiff", width=w, height=h, count=1, dtype="uint8", crs=N.CRS,
                    transform=from_origin(x0, y1, 30, 30), nodata=0) as d:
            d.write(a, 1)
        buf.write(m.read())
    return buf.getvalue()


def transport_factory(annual_ok: bool):
    win = N.albers_window(BB)
    calls = []

    def west_forest(w, h):       # west half deciduous forest, east half developed
        a = np.full((h, w), 22)
        a[:, : w // 2] = 41
        return a

    def t(url):
        calls.append(url)
        if "DescribeCoverage" in url:
            return (b"<gml:timePosition>1985-01-01T00:00:00.000Z</gml:timePosition>"
                    b"<gml:timePosition>2025-01-01T00:00:00.000Z</gml:timePosition>", "application/xml")
        if "year_data" in url and not annual_ok:
            return b'<ows:ExceptionText>Failed to read the coverage</ows:ExceptionText>', "application/xml"
        if "Tree-Canopy" in url or "tcc" in url:
            return tiff(win, lambda w, h: np.full((h, w), 40)), "image/geotiff"
        return tiff(win, west_forest), "image/geotiff"
    return t, calls


def test_falls_back_to_2021_and_records_why(tmp_path):
    t, calls = transport_factory(annual_ok=False)
    s = N.fetch(BB, tmp_path, transport=t)
    lc = s["land_cover"]
    assert lc["coverage"] == "NLCD_2021_Land_Cover_L48" and lc["year"] == 2021
    assert lc["tried"] and "Failed to read" in lc["tried"][0]["error"]
    assert s["tree_canopy"]["coverage"] == "nlcd_tcc_conus_2021_v2021-4" and s["tree_canopy"]["mean_pct"] == 40.0
    assert s["evidence"] == "MODELLED"


def test_annual_uses_latest_year_and_caches(tmp_path):
    t, calls = transport_factory(annual_ok=True)
    s = N.fetch(BB, tmp_path, transport=t)
    assert s["land_cover"]["year"] == 2025 and s["land_cover"]["tried"] == []
    assert "subset=time(%222025-01-01T00%3A00%3A00.000Z%22)" in s["land_cover"]["url"]
    n = len(calls)
    N.fetch(BB, tmp_path, transport=t)
    assert len(calls) == n                      # served from the cache


def test_grid_shares_and_leaf_type(tmp_path):
    t, _ = transport_factory(annual_ok=True)
    s = N.fetch(BB, tmp_path, transport=t)
    g, lc = s["grid"], s["land_cover"]
    assert len(lc["cells"]) == g["rows"] * g["cols"] and abs(g["cell_m"][0] - 30) < 1.5
    assert set(lc["shares"]) == {"22", "41"} and abs(sum(lc["shares"].values()) - 1) < 1e-3
    assert lc["forest"]["deciduous"] == lc["shares"]["41"] and lc["forest"]["evergreen"] == 0.0
    assert N.leaf_type(s, 10, 10) == "deciduous"
    assert N.leaf_type(s, g["cols"] * g["cell_m"][0] - 10, 10) is None
    assert N.leaf_type(s, -5, 10) is None
