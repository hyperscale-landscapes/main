"""US-NY brief, Stage 3: US hydrography (3DHP, NHDPlus HR, WBD), against a
fake transport so it runs offline. Checks clipping to the model, the
NHD-derived flag, the 3DHP -> NHDPlus HR fallback for catchments (and that
its failure is recorded, not fatal), and the downstream HU12 trace."""
import json
import urllib.parse

import pytest

from hyperscale_landscapes.providers import usgs_hydro as H

BB = {"min_lat": 43.18, "max_lat": 43.19, "min_lon": -76.36, "max_lon": -76.34}
MID = -76.35


def poly(x0, y0, x1, y1):
    return {"rings": [[[x0, y0], [x0, y1], [x1, y1], [x1, y0], [x0, y0]]]}     # Esri: outer rings clockwise


def transport(hr_fails=False):
    def fake(url):
        base, _, qs = url.partition("?")
        q = dict(urllib.parse.parse_qsl(qs))
        if q.get("f") == "json" and not base.endswith("/query"):
            return json.dumps({"copyrightText": f"credit for {base.rsplit('/', 2)[-2]}"})
        if base == H.FLOWLINE + "/query":
            return json.dumps({"features": [
                {"attributes": {"id3dhp": "a", "gnisidlabel": "Seneca River", "featuretypelabel": "Artificial Path",
                                "streamorder": 6, "mainstemid": "m1", "workunitid": "NHD"},
                 "geometry": {"paths": [[[-76.37, 43.185], [-76.33, 43.185]]]}},           # crosses the model
                {"attributes": {"id3dhp": "b", "gnisidlabel": None, "featuretypelabel": "Channel Line",
                                "streamorder": 1, "mainstemid": "m2", "workunitid": "NHD"},
                 "geometry": {"paths": [[[-76.50, 43.0], [-76.49, 43.0]]]}}]})             # in the query, off the model
        if base == H.WATERBODY + "/query":
            return json.dumps({"features": [{"attributes": {"id3dhp": "w", "gnisidlabel": "Pond", "areasqkm": 0.02,
                                                            "featuretypelabel": "Lake/Pond", "workunitid": "NHD"},
                                             "geometry": poly(-76.355, 43.182, -76.353, 43.184)}]})
        if base == H.CATCHMENT_3DHP + "/query":
            return json.dumps({"features": []})
        if base == H.CATCHMENT_HR + "/query":
            if hr_fails:
                return json.dumps({"error": {"code": 504, "message": "Gateway Time-out"}})
            return json.dumps({"features": [{"attributes": {"nhdplusid": 15000600012345, "areasqkm": 3.1},
                                             "geometry": poly(-76.37, 43.17, MID, 43.20)}]})
        if base == H.HU12 + "/query":
            if q.get("geometryType") == "esriGeometryEnvelope":
                return json.dumps({"features": [
                    {"attributes": {"huc12": "A", "name": "West", "tohuc": "B"}, "geometry": poly(-76.4, 43.1, MID, 43.3)},
                    {"attributes": {"huc12": "B", "name": "East", "tohuc": "C"}, "geometry": poly(MID, 43.1, -76.3, 43.3)}]})
            if q.get("geometryType") == "esriGeometryPoint":
                return json.dumps({"features": [{"attributes": {"huc12": "A", "name": "West", "tohuc": "B"}}]})
            code = q["where"].split("'")[1]
            rows = {"B": {"huc12": "B", "name": "East", "tohuc": "C"}}
            return json.dumps({"features": [{"attributes": rows[code]}] if code in rows else []})
        raise AssertionError(url)
    return fake


def test_streams_and_water_clipped_to_the_model(tmp_path):
    r = H.fetch(BB, tmp_path, transport())
    assert [f["id"] for f in r["flowlines"]] == ["a"] and r["flowlines"][0]["name"] == "Seneca River"
    xs = r["flowlines"][0]["xy"][0][0::2]
    W = (BB["max_lon"] - BB["min_lon"]) * 111320 * 0.7290      # cos(43.185°)
    assert min(xs) == 0 and abs(max(xs) - W) < 2               # cut at both model edges
    assert r["waterbodies"][0]["name"] == "Pond" and r["waterbodies"][0]["clip"]
    assert r["provenance"]["streams_and_water"] == "3DHP (NHD-derived here)"
    assert set(r["provenance"]["service_credits"]) == {"3dhp", "nhdplus_hr", "wbd"}
    assert "public domain" in r["attribution"]


def test_catchments_fall_back_to_nhdplus_hr_and_record_which(tmp_path):
    c = H.fetch(BB, tmp_path, transport())["catchments"]
    assert c["source"] == "NHDPlus HR" and len(c["items"]) == 1
    assert c["items"][0]["share_of_bbox"] == pytest.approx(0.5, abs=0.01)


def test_a_failing_catchment_service_is_recorded_not_fatal(tmp_path):
    r = H.fetch(BB, tmp_path, transport(hr_fails=True))
    assert r["catchments"]["items"] == [] and "504" in r["catchments"]["error"]
    assert r["flowlines"]                                        # the rest still arrives


def test_drains_to_follows_tohuc_and_names_nothing_outside_the_wbd(tmp_path):
    w = H.fetch(BB, tmp_path, transport())["watersheds"]
    assert [u["huc12"] for u in w["hu12"]] == ["A", "B"] or [u["huc12"] for u in w["hu12"]] == ["B", "A"]
    assert sum(u["share_of_bbox"] for u in w["hu12"]) == pytest.approx(1.0, abs=0.01)
    assert [u["name"] for u in w["downstream"]] == ["West", "East"]
    assert w["ends_at"] == "C" and "not in the WBD" in w["ends_note"] and not w["truncated"]


def test_second_run_is_served_from_the_cache(tmp_path):
    H.fetch(BB, tmp_path, transport())
    def refuse(url):
        raise AssertionError("network used: " + url)
    again = H.fetch(BB, tmp_path, refuse)
    assert again["flowlines"][0]["id"] == "a" and again["catchments"]["source"] == "NHDPlus HR"
