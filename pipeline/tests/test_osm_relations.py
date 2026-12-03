"""US-NY Stage 5 fix: a lake mapped as a relation reaches the bundle without
members (web.ql ends "out tags"); its whole outline is fetched, clipped to
the model plus a margin, and stored as closed rings the browser draws."""
from hyperscale_landscapes import osm_relations as R

BB = {"min_lat": 42.600, "max_lat": 42.610, "min_lon": -76.650, "max_lon": -76.620}


def ring(lon0, lat0, lon1, lat1):
    return [{"lat": lat0, "lon": lon0}, {"lat": lat0, "lon": lon1}, {"lat": lat1, "lon": lon1},
            {"lat": lat1, "lon": lon0}, {"lat": lat0, "lon": lon0}]


def lake():
    # a lake wider than the model, its outer ring in two ways, an island inside the model
    r = ring(-76.700, 42.500, -76.635, 42.700)
    return {"type": "relation", "id": 253831, "tags": {"natural": "water", "water": "lake", "name": "Cayuga Lake"},
            "members": [{"type": "way", "ref": 1, "role": "outer", "geometry": r[:3]},
                        {"type": "way", "ref": 2, "role": "outer", "geometry": r[2:]},
                        {"type": "way", "ref": 3, "role": "inner", "geometry": ring(-76.645, 42.604, -76.640, 42.606)}]}


def test_member_less_water_relation_is_filled_and_clipped():
    seen = []
    els = [{"type": "relation", "id": 253831, "tags": lake()["tags"]},
           {"type": "relation", "id": 9, "tags": {"landuse": "forest"}},             # not water: untouched
           {"type": "way", "id": 5, "tags": {"building": "yes"}, "geometry": ring(-76.63, 42.605, -76.629, 42.606)}]
    out, rep = R.fill_water_relations(els, BB, lambda q: seen.append(q) or {"elements": [lake()]})
    assert len(seen) == 1 and "rel(id:253831)" in seen[0] and "out geom" in seen[0]
    assert rep == [{"id": 253831, "name": "Cayuga Lake", "pieces": 1, "note": None}]
    rel = out[0]
    assert [m["role"] for m in rel["members"]] == ["outer", "inner"]
    for m in rel["members"]:
        g = m["geometry"]
        assert g[0] == g[-1] and len(g) >= 4                      # closed rings, as overpass.js needs
    lons = [p["lon"] for p in rel["members"][0]["geometry"]]
    assert min(lons) < BB["min_lon"] and max(lons) == -76.635    # clipped to the model plus a margin
    assert out[1:] == els[1:]


def test_nothing_to_fill_makes_no_request():
    els = [{"type": "relation", "id": 1, "tags": {"natural": "water"}, "members": lake()["members"]}]
    out, rep = R.fill_water_relations(els, BB, lambda q: (_ for _ in ()).throw(AssertionError("fetched")))
    assert out is els and rep == []


def test_relation_not_returned_is_left_and_reported():
    els = [{"type": "relation", "id": 7, "tags": {"water": "pond"}}]
    out, rep = R.fill_water_relations(els, BB, lambda q: {"elements": []})
    assert out == els and rep[0]["note"] == "relation not returned by Overpass"
