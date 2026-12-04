"""US-NY brief, Stage 2d: tools/georef_drawing.py on a synthetic US site plan drawn
at an engineering scale in feet (1" = 100'), with printed State Plane grid ticks in
US survey feet (NAD83 / New York Central, EPSG:2261). The tick fit recovers the
known transform, and points come back at their true place."""
import sys
from pathlib import Path

import numpy as np
import pytest
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import georef_drawing as G  # noqa: E402

EPSG = 2261
DENOM = G.parse_scale('1" = 100\'')
ROT, SCALE = 1.2, 1.004            # the sheet is turned a little and printed slightly large
# a known place: Baldwinsville, in State Plane feet
E0, N0 = Transformer.from_crs(4326, EPSG, always_xy=True).transform(-76.3512, 43.1849)
OFFSET_PT = np.array([300.0, 1500.0])


def world_ft_to_page(xy_ft):
    """Inverse of the drawing's true transform: State Plane feet -> page points (y down)."""
    a = np.radians(ROT)
    R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]]) * SCALE
    m = (np.asarray(xy_ft, float) - [E0, N0]) * G.US_SURVEY_FT @ np.linalg.inv(R).T
    pt = m / (G.PT_M * DENOM)
    return np.c_[pt[:, 0], -pt[:, 1]] + OFFSET_PT


def test_engineering_scales_in_feet():
    assert DENOM == 1200
    assert G.parse_scale("1 in = 50 ft") == 600 and G.parse_scale("1:2500") == 2500
    assert abs(G.PT_M * DENOM - 100 / 72 * G.US_SURVEY_FT) < 1e-5     # 1 pt = 100/72 ft
    with pytest.raises(ValueError):
        G.parse_scale("not to scale")


def test_tick_fit_recovers_a_known_transform():
    ticks_ft = np.array([[E0 + dx, N0 + dy] for dx in (-1000, 0, 1000) for dy in (-500, 500)], float)
    page = world_ft_to_page(ticks_ft) + np.random.default_rng(1).normal(0, 0.3, (len(ticks_ft), 2))  # 0.3 pt reading error
    fit = G.fit_ticks(page, ticks_ft, DENOM, EPSG)
    assert abs(fit.rot_deg - ROT) < 0.05 and abs(fit.scale - SCALE) < 0.001
    assert fit.rms < 0.5 and fit.n == 6
    # a building corner off the tick grid comes back within half a metre
    corner_ft = np.array([[E0 + 420, N0 - 260]])
    got_m = fit.page_to_world(world_ft_to_page(corner_ft))
    assert np.hypot(*(got_m[0] - corner_ft[0] * G.US_SURVEY_FT)) < 0.5
    lonlat = G.state_plane_to_wgs(got_m, EPSG)[0]
    assert -76.40 < lonlat[0] < -76.30 and 43.15 < lonlat[1] < 43.21
    s = fit.statement()
    assert s.startswith("fitted to printed State Plane grid ticks (NAD83 / New York Central (ftUS))") and "6 ticks" in s


def test_scottish_fit_statement_is_unchanged():
    f = G.Fit(1.234, 0.5, 1.0, np.zeros(2), np.zeros(2), 1000)
    assert f.statement() == "fitted to council red line: 1.2 m RMS, rotation 0.5°, scale ×1.00"


def test_tick_fit_refuses_too_few_or_collinear_ticks_and_other_crs():
    line = np.array([[0, 0], [100, 0], [200, 0]], float)
    with pytest.raises(ValueError):
        G.fit_ticks(line, line + [E0, N0], DENOM, EPSG)
    with pytest.raises(ValueError):
        G.fit_ticks(line[:2], line[:2], DENOM, EPSG)
    with pytest.raises(ValueError):
        G.fit_ticks(np.eye(3), np.eye(3), DENOM, 27700)
