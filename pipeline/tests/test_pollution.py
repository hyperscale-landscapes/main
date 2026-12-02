"""Pollution brief, Stage 1: SPRI workbook parsing, the permit join, placing
sites round the model, NAEI clipping, quantisation and class breaks. No
network: workbooks and grids are built in the test."""
import io
import math
import zipfile

import numpy as np
import pytest

from hyperscale_landscapes.providers import naei, spri
from hyperscale_landscapes.providers.xlsx import read_sheets

BB = {"min_lat": 56.0, "max_lat": 56.0144, "min_lon": -3.85, "max_lon": -3.82}     # about 1.9 x 1.6 km, near Larbert


def _xlsx(sheets: dict) -> bytes:
    """A minimal workbook with inline strings (enough for xlsx.read_sheets)."""
    def col(i):
        s = ""
        i += 1
        while i:
            i, r = divmod(i - 1, 26)
            s = chr(65 + r) + s
        return s
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        names = list(sheets)
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join(f'<sheet name="{n}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, n in enumerate(names))
                   + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i + 1}" Target="worksheets/sheet{i + 1}.xml"/>' for i in range(len(names)))
                   + "</Relationships>")
        for i, n in enumerate(names):
            rows = "".join(f'<row r="{j + 1}">' + "".join(
                f'<c r="{col(k)}{j + 1}" t="inlineStr"><is><t>{v}</t></is></c>' for k, v in enumerate(r) if v is not None)
                + "</row>" for j, r in enumerate(sheets[n]))
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml",
                       f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{rows}</sheetData></worksheet>')
    return buf.getvalue()


SITE_HEAD = ["NIC", "SPRI_YEAR", "SITE_NAME", "SITE_ADDRESS", "SITE_POST_CODE", "SITE_X_COORD", "SITE_Y_COORD",
             "COMPANY_NAME", "COMPANY_REGISTERED_NUMBER", "Activity code", "Activity code description"]


def test_workbooks_of_either_layout_parse_to_the_same_rows(tmp_path):
    """2020-21 spell the flags out and call the sheet 'Sites'; 2025 uses ART/BRT/NE and 'TOTAL RELEASE'."""
    old = {"Sites": [SITE_HEAD, ["7", "2021", "Carron Works", "Stenhouse Rd", "FK2", "288900", "682700", "Acme Recycling Ltd", "SC1", "5(d)", "Landfills"]],
           "Pollutants": [["NIC", "SITE_NAME", "Activity code", "SPRI_YEAR", "MEDIUM", "POLLUTANT_NAME", "THRESHOLD", "ART/BRT", "TOTAL_RELEASE", "UNITS"],
                          ["7", "x", "5(d)", "2021", "Air", "Methane", "10000", "ABOVE REPORTING THRESHOLD", "89000", "Kilograms"],
                          ["7", "x", "5(d)", "2021", "Water", "Zinc", "100", "NOT APPLICABLE", "", "Kilograms"]],
           "Waste": [["NIC", "SITE_NAME", "Activity code", "SPRI_YEAR", "WASTE_TYPE", "TRANSFER_TYPE", "QUANTITY"],
                     ["7", "x", "5(d)", "2021", "Hazardous", "Disposal", "15.5"]]}
    new = {"Returns": [SITE_HEAD, ["7", "2025", "Carron Works", "Stenhouse Rd", "FK2", "", "", "Acme Recycling Ltd", "SC1", "5(d)", "Landfills"]],
           "Pollutants": [["NIC", "SITE_NAME", "Activity code", "SPRI_YEAR", "MEDIUM", "POLLUTANT_NAME", "THRESHOLD", "ART/BRT/NE", "TOTAL RELEASE", "Unit"],
                          ["7", "x", "5(d)", "2025", "Air", "Methane", "10000", "ART", "91000", "Kilograms"],
                          ["7", "x", "5(d)", "2025", "Air", "Tritium", "1", "BRT", "", "Mega Becquerels"],
                          ["7", "x", "5(d)", "2025", "Air", "Lead", "200", "NE", "", "Kilograms"]],
           "Waste": [["NIC", "SITE_NAME", "Activity code", "SPRI_YEAR", "WASTE_TYPE", "TRANSFER_TYPE", "QUANTITY"]]}
    (tmp_path / "a.xlsx").write_bytes(_xlsx(old))
    (tmp_path / "b.xlsx").write_bytes(_xlsx(new))
    s21, r21 = spri.parse_workbook(read_sheets(tmp_path / "a.xlsx"), 2021)
    s25, r25 = spri.parse_workbook(read_sheets(tmp_path / "b.xlsx"), 2025)
    assert s21["7"]["bng"] == [288900.0, 682700.0] and s21["7"]["operator"] == "Acme Recycling Ltd"
    assert s25["7"]["bng"] is None                       # no usable coordinates in that year
    assert r21 == [["7", 2021, "Air", "Methane", "ART", 89000.0, "kg", None, None],
                   ["7", 2021, "Waste transfer", "Hazardous waste, disposal", "ART", 15.5, "tonnes", None, None]]
    assert [r[3:7] for r in r25] == [["Methane", "ART", 91000.0, "kg"], ["Tritium", "BRT", None, "MBq"]]   # NE dropped


def _permit(no, holder, desc, e, n, layer=spri.INDUSTRIAL_LAYER, level="PPC Part A"):
    return {"layer": layer, "authorisation_no": no, "holder": holder, "description": desc, "level": level,
            "activity": "x", "ngr": None, "ngr_precision_m": None, "bng": [e, n]}


def test_the_permit_join_needs_a_name_and_ignores_place_words():
    s = [{"nic": "1", "operator": "Central Demolition (Recycling) Limited", "name": "West Carron Landfill, Stenhouse Rd, Falkirk", "bng": [288000, 682000]},
         {"nic": "2", "operator": "Envirotreat Scotland Limited", "name": "Carron Works Transfer Station, Falkirk", "bng": [289000, 682000]},
         {"nic": "3", "operator": "Nobody Ltd", "name": "Somewhere", "bng": [290000, 682000]}]
    permits = [_permit("A1", "Central Demolition (Recycling) Ltd", "West Carron Landfill", 288090, 682000),
               _permit("A2", "MOTOR FUEL LIMITED", "Carron service station, Falkirk", 289050, 682000),      # shares only place words
               _permit("A3", "ENVIROTREAT SCOTLAND LIMITED", "Carron Works", 289400, 682000, layer="Waste - Permit", level="WML"),
               _permit("A4", "Nobody Ltd", "Somewhere", 291000, 682000)]                                   # 1 km away: too far
    j = spri.join_permits(s, permits)
    assert j["1"][0]["authorisation_no"] == "A1" and j["1"][2] == "operator and site name" and j["1"][1] == 90.0
    assert j["2"][0]["authorisation_no"] == "A3"           # not the nearer petrol station
    assert "3" not in j                                    # no join by distance alone, nor beyond the radius


def test_sites_are_placed_in_the_app_frame_with_distance_beyond_the_edge():
    place, W, H = spri.app_frame(BB)
    from hyperscale_landscapes.providers.arcgis import transformer
    e, n = transformer(4326, 27700).transform((BB["min_lon"] + BB["max_lon"]) / 2, (BB["min_lat"] + BB["max_lat"]) / 2)
    mid = place(e, n)
    assert mid["in_bbox"] and abs(mid["app"][0] - W / 2) < 1 and abs(mid["app"][1] - H / 2) < 1
    east = place(e + W / 2 + 1000, n)                       # 1 km beyond the east edge
    assert not east["in_bbox"] and abs(east["outside_m"] - 1000) < 25 and 80 < east["bearing_deg"] < 100


def test_ascii_grids_parse_and_clip_to_whole_cells():
    hdr, a = naei.parse_asc("ncols 4\nnrows 3\nxllcorner -50000\nyllcorner -50000\ncellsize 1000\nNODATA_value -9999\n"
                            "1 2 3 4\n5 -9999 7 8\n9 10 11 12\n")
    assert a.shape == (3, 4) and math.isnan(a[1, 1]) and a[0, 0] == 1        # row 0 north
    # an envelope over the SE cell only (x -47000..-46000, y -50000..-49000)
    assert naei.clip_window(hdr, (-46900, -49900, -46100, -49100)) == (2, 3, 1, 1)
    # straddling two columns and two rows
    r0, c0, h, w = naei.clip_window(hdr, (-48500, -49500, -47500, -48500))
    assert (r0, c0, h, w) == (1, 1, 2, 2) and a[r0, c0 + 1] == 7


def test_quantisation_round_trips_within_half_a_step():
    v = np.array([[0.0, 0.18, 6.5], [np.nan, 19.9, -2.0]])
    q = naei.quantise(v)
    back = naei.dequantise(q["q"], q["scale"], q["offset"], q["nodata"])
    assert np.isnan(back[1, 0]) and q["q"][1, 0] == naei.NODATA_U16
    ok = np.isfinite(v)
    assert np.max(np.abs(back[ok] - v[ok])) <= q["scale"] / 2 + 1e-12 and q["offset"] == -2.0


def test_model_cell_shares_add_up_to_the_model_area():
    from hyperscale_landscapes.providers.arcgis import bng_envelope
    env = bng_envelope(BB, 1000)
    x0, n0 = math.floor((env[0] + 50000) / 1000) * 1000 - 50000, math.ceil((env[3] + 50000) / 1000) * 1000 - 50000
    w, h = math.ceil((env[2] - x0) / 1000), math.ceil((n0 - env[1]) / 1000)
    share = naei.model_cells(BB, (x0, n0), w, h)
    place, W, H = spri.app_frame(BB)
    assert share.sum() * 1e6 == pytest.approx(W * H, rel=0.01)
    assert share[0].sum() == 0 and share[-1].sum() == 0      # the extra ring of cells lies outside the model


def test_quantile_breaks_collapse_ties():
    assert naei.quantile_breaks(range(1, 11), k=5) == pytest.approx([2.8, 4.6, 6.4, 8.2])
    assert naei.quantile_breaks([1, 1, 1, 1, 5], k=5) == [1.0, pytest.approx(1.8)]
    assert naei.quantile_breaks([], k=5) == []


def test_grid_nodes_follow_bng_into_the_app_frame():
    """A cell corner lands where BNG puts it in the model's frame: the model's
    centre, taken through BNG and back, is the frame's centre."""
    from hyperscale_landscapes.providers.arcgis import transformer
    place, W, H = spri.app_frame(BB)
    e, n = transformer(4326, 27700).transform((BB["min_lon"] + BB["max_lon"]) / 2, (BB["min_lat"] + BB["max_lat"]) / 2)
    nodes = naei.nodes_app(BB, (e, n), 2, 1)
    assert len(nodes) == 3 * 2 * 2
    assert abs(nodes[0] - W / 2) < 1 and abs(nodes[1] - H / 2) < 1            # NW corner of cell (0, 0)
    dx, dy = nodes[2] - nodes[0], nodes[3] - nodes[1]                          # one cell east along the row
    assert 990 < math.hypot(dx, dy) < 1010 and abs(dy) < 60                    # 1 km, turned a little (grid convergence)
    assert nodes[7] < nodes[1] - 900                                           # the next row is a cell south
