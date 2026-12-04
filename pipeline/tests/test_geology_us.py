"""US-NY brief, Stage 3: bedrock along the walls from USGS SGMC (New York:
NYS Museum 1:250,000), with synthetic polygons: the same wall points and
compact unit table as the Scottish walls, and the scale caption."""
from shapely.geometry import box

from hyperscale_landscapes.providers import geology_us as G
from hyperscale_landscapes.providers.subsurface import wall_points

BB = {"min_lat": 42.595, "max_lat": 42.609, "min_lon": -76.655, "max_lon": -76.616}
MID = -76.6355


def data():
    return {"file": {"url": "x"}, "refs": {"NY001": "NYS Museum 1999, 1:250,000"},
            "polys": [(box(-77, 42, MID, 43), "NYwater;1"), (box(MID, 42, -76, 43), "NYDg;5")],
            "units": {"NYwater;1": {"unit_name": "water", "unit_age": "Holocene", "rocktype1": "water", "map_ref": "NY001",
                                    "map_sym1": "water"},
                      "NYDg;5": {"unit_name": "Genesee Group", "unit_age": "Upper Devonian", "rocktype1": "shale",
                                 "map_ref": "NY001", "map_sym1": "Dg"}}}


def test_walls_use_the_scottish_points_and_split_at_the_contact():
    g = G.fetch(BB, data=data())
    w = g["walls"]
    assert [u["map_sym"] for u in w["units"]] == ["water", "Dg"] or [u["map_sym"] for u in w["units"]] == ["Dg", "water"]
    pts = wall_points(BB)
    for s in G.SIDES:
        assert w["sides"][s]["m"] == [round(p[2], 1) for p in pts[s]]
        assert -1 not in w["sides"][s]["bedrock"]
    south = [w["units"][i]["map_sym"] for i in w["sides"]["south"]["bedrock"]]
    west_of = [p[0] < MID for p in pts["south"]]
    assert all((sym == "water") == w_ for sym, w_ in zip(south, west_of) if abs(pts["south"][0][0] - MID) > 1e-9)
    assert set(w["units"][i]["map_sym"] for i in w["sides"]["west"]["bedrock"]) == {"water"}
    assert set(w["units"][i]["map_sym"] for i in w["sides"]["east"]["bedrock"]) == {"Dg"}


def test_scale_and_missing_layers_are_stated():
    g = G.fetch(BB, data=data())
    assert g["scale"]["source_scale"] == "1:250,000" and "1:50,000" in g["caption"]
    assert g["layers"] == ["bedrock"] and "superficial" in g["not_included"]
    assert g["sources"]["map_references"] == {"NY001": "NYS Museum 1999, 1:250,000"}
    assert g["nonCommercial"] is False and "public domain" in g["attribution"]
