"""US-NY brief, Stage 3: NAIP baked in the Python tier, with a fake STAC and
local 4-band UTM GeoTIFFs: the year rule (latest year that covers the whole
model; partial years skipped and recorded), the mosaic frame, and the JPEG."""
import io

import numpy as np
import rasterio
from PIL import Image
from pyproj import Transformer
from rasterio.transform import from_origin

from hyperscale_landscapes.providers import naip as N

BB = {"min_lat": 42.62111, "max_lat": 42.63549, "min_lon": -73.79153, "max_lon": -73.75247}
MID = (BB["min_lon"] + BB["max_lon"]) / 2


def poly(w, s, e, n):
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}


def utm_tif(path, w, s, e, n, rgb):
    t = Transformer.from_crs(4326, 26918, always_xy=True)
    xs, ys = t.transform([w, e, w, e], [s, s, n, n])
    x0, y1 = min(xs), max(ys)
    W, H = int((max(xs) - x0) / 2) + 1, int((y1 - min(ys)) / 2) + 1
    with rasterio.open(path, "w", driver="GTiff", width=W, height=H, count=4, dtype="uint8", crs="EPSG:26918",
                       transform=from_origin(x0, y1, 2, 2), nodata=0) as d:
        for b in range(3):
            d.write(np.full((H, W), rgb[b], dtype="uint8"), b + 1)
        d.write(np.full((H, W), 200, dtype="uint8"), 4)
    return str(path)


def fixture(tmp_path):
    pad = 0.002
    west = utm_tif(tmp_path / "w.tif", BB["min_lon"] - pad, BB["min_lat"] - pad, MID + pad, BB["max_lat"] + pad, (200, 10, 10))
    east = utm_tif(tmp_path / "e.tif", MID - pad, BB["min_lat"] - pad, BB["max_lon"] + pad, BB["max_lat"] + pad, (10, 10, 200))
    items = [
        {"id": "ny_2024_w", "geometry": poly(BB["min_lon"] - pad, BB["min_lat"] - pad, MID, BB["max_lat"] + pad),
         "properties": {"naip:year": "2024", "datetime": "2024-06-28T16:00:00Z", "gsd": 0.6},
         "assets": {"image": {"href": west}}},
        {"id": "ny_2022_w", "geometry": poly(BB["min_lon"] - pad, BB["min_lat"] - pad, MID + pad, BB["max_lat"] + pad),
         "properties": {"naip:year": "2022", "datetime": "2022-07-31T16:00:00Z", "gsd": 0.6},
         "assets": {"image": {"href": west}}},
        {"id": "ny_2022_e", "geometry": poly(MID - pad, BB["min_lat"] - pad, BB["max_lon"] + pad, BB["max_lat"] + pad),
         "properties": {"naip:year": "2022", "datetime": "2022-07-31T16:00:00Z", "gsd": 0.6},
         "assets": {"image": {"href": east}}},
    ]
    calls = []

    def get_json(url, body=None):
        calls.append(url)
        assert url == N.STAC, "no token is needed for local files"
        return {"features": items}
    return get_json, calls


def test_partial_latest_year_is_skipped_and_recorded(tmp_path):
    get_json, _ = fixture(tmp_path)
    r = N.bake(BB, tmp_path / "cache", width_px=256, get_json=get_json)
    assert r["year"] == 2022 and [i["id"] for i in r["items"]] == ["ny_2022_e", "ny_2022_w"]
    assert r["skipped_years"] and r["skipped_years"][0]["year"] == 2024 and "covers 50%" in r["skipped_years"][0]["reason"]
    assert r["screen_only"] and not r["nonCommercial"] and "2022" in r["attribution"]


def test_mosaic_is_north_up_rgb_over_the_bbox(tmp_path):
    get_json, calls = fixture(tmp_path)
    r = N.bake(BB, tmp_path / "cache", width_px=256, get_json=get_json)
    im = np.asarray(Image.open(r["path"]))
    assert im.shape == (r["height_px"], 256, 3) and r["height_px"] == N.size_px(BB, 256)[1]
    left, right = im[:, 20].mean(axis=0), im[:, -20].mean(axis=0)
    assert left[0] > 150 and left[2] < 60          # west image: red
    assert right[2] > 150 and right[0] < 60        # east image: blue
    assert (im.sum(axis=2) > 0).all()              # no gaps
    assert r["bytes"] == len(open(r["path"], "rb").read())
    n = len(calls)
    N.bake(BB, tmp_path / "cache", width_px=256, get_json=get_json)
    assert len(calls) == n                         # cached


def test_jpeg_round_trips():
    rgb = np.zeros((8, 16, 3), dtype=np.uint8)
    rgb[..., 1] = 128
    im = Image.open(io.BytesIO(N.jpeg(rgb)))
    assert im.size == (16, 8) and im.mode == "RGB"
