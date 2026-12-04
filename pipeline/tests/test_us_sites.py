"""US-NY brief, Stage 2: the schema for US sites, the five site records, and
the tiered rule for Indigenous nations and territory (boundary test, release
gate, Tier A clipping, public view)."""
import copy
import json
import re
from pathlib import Path

import jsonschema
import pytest

from hyperscale_landscapes import indigenous as ind

DATA = Path(__file__).resolve().parents[2] / "data" / "sites"
US = ["cayuga-lansing", "lysander", "tonawanda-coke", "ilion-remington", "kenwood-albany"]
RELEASED = {"cayuga-lansing", "ilion-remington", "kenwood-albany"}   # release gate cleared, 3 and 4 Dec 2026
SCHEMA = json.loads((DATA / "schema.json").read_text())


def _site(i):
    return json.loads((DATA / f"{i}.geojson").read_text())


# ------------------------------------------------------------------ schema and records

def test_us_sites_validate_and_only_released_sites_are_public():
    idx = {s["id"]: s for s in json.loads((DATA / "index.json").read_text())["sites"]}
    for i in US:
        jsonschema.validate(_site(i), SCHEMA)
        assert idx[i]["region"] == "US-NY" and idx[i]["dev_only"] is (i not in RELEASED), i


def test_scottish_sites_have_no_region_and_still_validate():
    for s in json.loads((DATA / "index.json").read_text())["sites"]:
        if s["id"] in US:
            continue
        p = json.loads((DATA / s["file"]).read_text())
        assert "region" not in p["properties"] and "region" not in s, s["id"]   # GB-SCT by default
        jsonschema.validate(p, SCHEMA)


def test_us_sites_must_carry_jurisdiction_and_indigenous_context():
    for key in ("jurisdiction", "indigenous_context"):
        f = _site("lysander")
        del f["properties"][key]
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(f, SCHEMA)


def test_stamp_is_not_modelled():
    assert not (DATA / "stamp-alabama.geojson").exists()
    assert "stamp" not in json.dumps(json.loads((DATA / "index.json").read_text())).lower()


def test_converted_figures_are_labelled():
    for i in US:
        p = _site(i)["properties"]
        conv = p.get("unit_conversions", {})
        if p.get("stated_floor_area_sqft"):
            assert p["stated_floor_area_m2"] == round(p["stated_floor_area_sqft"] * 0.09290304), i
            assert conv.get("stated_floor_area_m2", "").startswith("converted from"), i
        if p.get("stated_site_area_ha") is not None:
            assert "stated_site_area_ha" in conv, i


def test_tonawanda_is_named_by_town_and_county():
    p = _site("tonawanda-coke")["properties"]
    assert "Town of Tonawanda, Erie County" in p["name"] and "Town of Tonawanda, Erie County" in p["notes"]


def test_events_and_contact_logs_name_no_individuals():
    # Bodies and events only (brief rule 4; Stage 0d): no personal-name fields anywhere.
    for i in US:
        p = _site(i)["properties"]
        for e in p["events"]:
            assert set(e) <= {"date", "event", "source", "confidence"}
        for c in p["indigenous_context"]["contact_log"]:
            assert set(c) == {"date", "body", "event"}


def test_parcel_and_remediation_red_lines_validate_with_their_kind():
    rl = {"ref": "C622036E", "evidence": "documented", "source": "NYS DEC", "retrieved": "2026-12-03",
          "area_ha": 2.47, "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}}
    v = jsonschema.Draft202012Validator({**SCHEMA["$defs"]["red_line"], "$defs": SCHEMA["$defs"]})
    assert v.is_valid({**rl, "kind": "remediation site boundary"})
    assert not v.is_valid({**rl, "kind": "site boundary"})   # only the three named kinds


# ------------------------------------------------------------------ boundary test

BB = {"min_lat": 43.0, "max_lat": 43.0144, "min_lon": -75.0197, "max_lon": -74.9803}   # ~3.2 x 1.6 km


def _square(lon0, lat0, d=0.01, name="Synthetic Territory"):
    ring = [[lon0, lat0], [lon0 + d, lat0], [lon0 + d, lat0 + d], [lon0, lat0 + d], [lon0, lat0]]
    return {"type": "Feature", "properties": {"NAME": name}, "geometry": {"type": "Polygon", "coordinates": [ring]}}


def test_boundary_in_the_apron_but_not_the_model_intersects():
    t = _square(-75.0197 + 0.0, 43.0144 + 0.009)          # ~1 km north of the model
    r = ind.boundary_test(BB, [t])
    assert r["intersects"] and 900 < r["features"][0]["distance_m"] < 1100


def test_boundary_beyond_the_apron_does_not_intersect():
    t = _square(-75.0197, 43.0144 + 0.02)                  # ~2.2 km north: beyond the 1.6 km apron
    assert not ind.boundary_test(BB, [t])["intersects"]


def test_a_crossing_forces_tier_a_whatever_is_entered():
    ic = {"tier": "C", "boundary_intersects": True, "decided_by": "JC", "contact_status": "notified"}
    assert ind.effective_tier(ic) == "A"
    ok, why = ind.release_check(ic)
    assert not ok and "Tier A" in why


@pytest.mark.parametrize("tier,status,ok", [
    ("A", "notified", False), ("A", "in dialogue", False), ("A", "agreed", True),
    ("B", "none", False), ("B", "notified", True), ("B", "declined", False),
    ("C", "none", False), ("C", "in dialogue", True), ("C", "agreed", True), ("C", "declined", False)])
def test_release_gate(tier, status, ok):
    ic = {"tier": tier, "boundary_intersects": tier == "A", "decided_by": "JC", "contact_status": status}
    assert ind.release_check(ic)[0] is ok


def test_release_gate_refuses_an_undecided_tier_and_every_us_site_now():
    assert not ind.release_check({"tier": None, "proposed_tier": "C", "boundary_intersects": False,
                                  "decided_by": None, "contact_status": "agreed"})[0]
    for i in US:   # contact is JC's: Cayuga-Lansing in dialogue (3 Dec 2026); the rest undecided
        assert ind.release_check(_site(i)["properties"]["indigenous_context"])[0] is (i in RELEASED), i


def test_tier_a_keeps_nothing_inside_the_boundary():
    terr = [_square(-75.0, 43.0, d=0.01)]
    inside = {"type": "Feature", "tags": {"building": "yes"},
              "geometry": {"type": "Point", "coordinates": [-74.995, 43.005]}}
    across = {"type": "Feature", "tags": {"highway": "primary"},
              "geometry": {"type": "LineString", "coordinates": [[-75.01, 43.005], [-74.995, 43.005]]}}
    away = {"type": "Feature", "tags": {"building": "yes"}, "geometry": {"type": "Point", "coordinates": [-75.02, 43.005]}}
    kept, n = ind.outside([inside, across, away], terr)
    assert n == 2 and len(kept) == 2
    from shapely.geometry import shape
    t = shape(terr[0]["geometry"])
    assert all(not shape(f["geometry"]).intersection(t).length and not shape(f["geometry"]).within(t) for f in kept)


def test_cultural_places_dropped_for_a_and_b_counted_not_named():
    fs = [{"tags": {"historic": "memorial", "name": "X"}}, {"tags": {"heritage": "2"}}, {"tags": {"building": "yes"}}]
    for tier, n in (("A", 2), ("B", 2), ("C", 0), (None, 0)):
        kept, dropped = ind.drop_cultural(fs, tier)
        assert dropped == n and len(kept) == 3 - n


def test_public_view_carries_no_contact_log_or_governance_detail():
    ic = copy.deepcopy(_site("cayuga-lansing")["properties"]["indigenous_context"])
    ic["contact_log"] = [{"date": "2026-12-10", "body": "Cayuga Nation", "event": "notified"}]
    ic["nations"][0]["statement"] = {"quote": "q", "source": "https://example.org/s", "date": "2026-01-01"}
    v = ind.public_view(ic)
    note = v.pop("site_note")                      # JC's own text, shown as written
    assert set(note) == {"text", "short", "by", "date"}   # sources_to_supply stays in the record
    s = json.dumps(v)
    assert "contact" not in s and "governing_bodies" not in s and "relation" not in s and "decided" not in s
    assert v["tier"] == "C" and v["nations"][0] == {"self_name": "Cayuga Nation", "statement": ic["nations"][0]["statement"]}


def test_contact_log_is_read_only_in_indigenous_py():
    # contact_log never reaches a bundle, export or manifest: no code outside
    # indigenous.py (and the schema) mentions it.
    root = Path(__file__).resolve().parents[2]
    hits = [p for d in ("pipeline/hyperscale_landscapes", "web/js", "tools")
            for p in (root / d).rglob("*") if p.suffix in (".py", ".js", ".mjs")
            and p.name != "indigenous.py" and re.search(r"contact_log|indigenous_context", p.read_text(errors="ignore"))]
    assert not hits, hits
