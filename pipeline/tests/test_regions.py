"""US-NY brief, Stage 3: the region switch. GB declares what the code did
before regions existed (EPSG:27700, Scottish LiDAR first); US-NY works in UTM
on NAD83(2011); anywhere else in WGS84 UTM."""
import json
from pathlib import Path

import numpy as np
import pytest

from hyperscale_landscapes import regions
from hyperscale_landscapes.providers import BBox, canopy
from hyperscale_landscapes.providers.elevation import _bbox_osgb_bounds

DATA = Path(__file__).resolve().parents[2] / "data" / "sites"
SITES = json.loads((DATA / "index.json").read_text())["sites"]


def _props(s):
    return json.loads((DATA / s["file"]).read_text())["properties"]


def test_absent_region_is_scotland_and_unknown_codes_are_refused():
    assert regions.get(None) is regions.GB_SCT
    with pytest.raises(ValueError):
        regions.get("US-CA")


def test_every_scottish_site_stays_on_the_national_grid():
    for s in SITES:
        if s.get("region") == "US-NY":
            continue
        p = _props(s)
        bb = p["model_bbox"]
        assert regions.for_site(p) is regions.GB_SCT, s["id"]
        # by bbox alone, a site south of 55.3°N (Chapelcross) is "GB": the same CRS, canopy and woodland
        r = regions.for_bbox(bb)
        assert r in (regions.GB_SCT, regions.GB), s["id"]
        assert regions.crs_for(bb) == 27700 and r.canopy_lidar == "srsp" and r.woodland == ("nfi", "nwss")
    assert regions.GB_SCT.elevation[0] == "lidar"


def test_us_sites_take_utm_on_nad83_2011_by_longitude():
    want = {"tonawanda-coke": 6346}           # 78.93°W: zone 17N; the rest are east of 78°W
    for s in SITES:
        if s.get("region") != "US-NY":
            continue
        p = _props(s)
        bb = p["model_bbox"]
        assert regions.for_site(p) is regions.US_NY and regions.for_bbox(bb) is regions.US_NY, s["id"]
        assert regions.crs_for(bb) == want.get(s["id"], 6347), s["id"]
    assert regions.US_NY.canopy_lidar is None and "lidar" not in regions.US_NY.elevation


def test_elsewhere_is_wgs84_utm():
    oslo = {"min_lat": 59.9, "max_lat": 59.92, "min_lon": 10.7, "max_lon": 10.74}
    assert regions.for_bbox(oslo) is regions.GLOBAL and regions.crs_for(oslo) == 32632
    assert regions.GLOBAL.working_crs(-70.6, -33.4) == 32719


def test_canopy_grid_on_the_national_grid_is_unchanged():
    box = BBox(55.78, 55.80, -2.38, -2.33)
    assert canopy._bounds(box, 27700) == _bbox_osgb_bounds(box, pad_m=0.0)


def test_canopy_masks_land_in_the_working_crs():
    from pyproj import Transformer
    from rasterio.transform import from_origin
    lon, lat = -76.3512, 43.1849
    x, y = Transformer.from_crs(4326, 6347, always_xy=True).transform(lon, lat)
    t = from_origin(x - 10, y + 10, 1.0, 1.0)
    m = canopy._mask([{"type": "node", "lon": lon, "lat": lat, "tags": {"building": "yes"}}],
                     lambda tg: True, t, (20, 20), 2.0, crs="EPSG:6347")
    assert m[10, 10] and not m[0, 0] and np.argwhere(m).mean(0).round().tolist() == [10.0, 10.0]
