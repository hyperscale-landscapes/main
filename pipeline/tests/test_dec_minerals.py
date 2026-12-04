"""US-NY brief, Stage 3: DEC wells and mines with a fake data.ny.gov: well
names are never requested, operator and permittee names survive only when
plainly an organisation, unrecorded depths are not zeros, and the buffer."""
import urllib.parse

from hyperscale_landscapes.providers import dec_minerals as M

BB = {"min_lat": 43.000, "max_lat": 43.014, "min_lon": -78.930, "max_lon": -78.890}
IN, NEAR, FAR = (-78.910, 43.007), (-78.885, 43.007), (-78.800, 43.007)


def fake(seen):
    def get_json(url):
        seen.append(url)
        if "/api/views/" in url:
            return {"name": "x", "metadata": {"custom_fields": {"Disclaimers": {"Limitations": "as is"}}}}
        ds = url.split("/resource/")[1].split(".json")[0]
        if ds == M.WELLS:
            return [{"api_well_number": "1", "company_name": "Dunlop Tire & Rubber Co.", "well_type": "NL",
                     "well_status": "PA", "true_vertical_depth_ft": "0", "drilled_depth_ft": "0",
                     "surface_longitude": str(IN[0]), "surface_latitude": str(IN[1])},
                    {"api_well_number": "2", "company_name": "John Q Farmer", "well_type": "GD", "well_status": "UM",
                     "drilled_depth_ft": "760", "surface_longitude": str(NEAR[0]), "surface_latitude": str(NEAR[1])},
                    {"api_well_number": "3", "company_name": "Far Gas Inc", "surface_longitude": str(FAR[0]),
                     "surface_latitude": str(FAR[1])}]
        if ds == M.ORPHANED:
            return [{"api_well_number": "9", "company_name": "", "well_status": "UN",
                     "surface_longitude": str(NEAR[0]), "surface_latitude": str(NEAR[1])}]
        return [{"mine_id_number": "7", "permittee_name": "Mary Smith", "mine_name": "Smith Pit", "commodity": "Sand & Gravel",
                 "latitude": str(IN[1]), "longitude": str(IN[0]), "acres_affected": "4.5"},
                {"mine_id_number": "8", "permittee_name": "Cargill Inc", "mine_name": "Cayuga Mine", "commodity": "Salt",
                 "underground_mine": "Y", "latitude": str(NEAR[1]), "longitude": str(NEAR[0])}]
    return get_json


def test_well_names_are_never_requested():
    seen = []
    M.fetch(BB, get_json=fake(seen))
    for u in seen:
        if "/resource/" in u:
            cols = urllib.parse.parse_qs(urllib.parse.urlparse(u).query)["$select"][0].split(",")
            assert "well_name" not in cols


def test_names_kept_only_for_organisations_and_depths():
    s = M.fetch(BB, get_json=fake([]))
    w = {x["api"]: x for x in s["wells"]}
    assert set(w) == {"1", "2"}                                   # 3 is beyond the buffer
    assert w["1"]["operator"] == "Dunlop Tire & Rubber Co." and w["1"]["depth_ft"] is None and w["1"]["in_bbox"]
    assert w["2"]["operator"] is None and w["2"]["operator_note"] == M.WITHHELD and w["2"]["depth_ft"] == 760
    o = s["orphaned_wells"][0]
    assert o["operator"] is None and "operator_note" not in o and "100 m" in o["location"]["accuracy"]
    m = {x["mine_id"]: x for x in s["mines"]}
    assert m["7"]["permittee"] is None and m["7"]["name"] is None    # a person's pit is not named
    assert m["8"]["permittee"] == "Cargill Inc" and m["8"]["name"] == "Cayuga Mine" and m["8"]["underground"]
    assert "Mary" not in str(s) and "Farmer" not in str(s) and "Smith" not in str(s)
    assert s["evidence"] == "REGULATORY" and s["counts"]["mines"] == {"in_bbox": 1, "in_buffer": 1}


def test_organisation_test():
    for name in ("Town of Tonawanda Highway Dept.", "NYSEG", "Meridian Gas Co.", "Iroquois Gas Transmission"):
        assert M.organisation(name) or name == "NYSEG"
    for name in ("John Smith", "Smith, J & M", ""):
        assert M.organisation(name) is None
