"""US-NY brief, Stage 3: DEC remediation sites with fake data.ny.gov and
ArcGIS transports: owner/operator columns are never requested, rows group by
programme number, the buffer, and boundaries clipped and labelled as
remediation site boundaries (never application red lines)."""
import json
import urllib.parse

from hyperscale_landscapes.providers import dec_remediation as D

BB = {"min_lat": 43.000, "max_lat": 43.014, "min_lon": -78.930, "max_lon": -78.890}
IN = (-78.910, 43.007)
NEAR = (-78.885, 43.007)        # ~400 m east of the model
FAR = (-78.800, 43.007)         # ~7 km east


def rows():
    def r(pn, lonlat, **kw):
        return {"program_number": pn, "program_type": kw.get("t", "HW"), "program_facility_name": kw.get("name", pn),
                "siteclass": kw.get("cls", "02"), "latitude": str(lonlat[1]), "longitude": str(lonlat[0]),
                **{k: v for k, v in kw.items() if k in ("contaminants", "control_type", "ou")}}
    return [r("915055", IN, name="Coke Works", contaminants="benzene", ou="01"),
            r("915055", IN, name="Coke Works", contaminants="coal tar", control_type="Deed Restriction", ou="02"),
            r("C915999", NEAR, t="BCP", cls="A", name="River Lot"),
            r("915777", FAR, name="Far Away")]


def get_json_factory(seen):
    def get_json(url):
        seen.append(url)
        if "/api/views/" in url:
            return {"name": "Environmental Remediation Sites", "rowsUpdatedAt": 1, "license": None,
                    "attribution": "NYSDEC", "metadata": {"custom_fields": {"Notes": {"Notes": "Any documentation ..."}}}}
        return rows()
    return get_json


def transport(url):
    ring = [[-78.915, 43.005], [-78.915, 43.009], [-78.905, 43.009], [-78.905, 43.005], [-78.915, 43.005]]  # clockwise
    return json.dumps({"features": [{"attributes": {"SITECODE": "915055", "SITENAME": "Coke Works",
                                                    "PROGRAM": "State Superfund Program   ", "SITECLASS": "02"},
                                     "geometry": {"rings": [ring]}}]})


def test_owner_columns_are_never_requested(tmp_path):
    seen = []
    D.fetch(BB, tmp_path, get_json=get_json_factory(seen), transport=transport)
    q = urllib.parse.parse_qs(urllib.parse.urlparse(next(u for u in seen if "/resource/" in u)).query)
    cols = q["$select"][0].split(",")
    assert not [c for c in cols if c.startswith(("owner", "operator", "disposal"))]
    assert "within_box(georeference," in q["$where"][0]


def test_grouping_buffer_and_boundaries(tmp_path):
    s = D.fetch(BB, tmp_path, get_json=get_json_factory([]), transport=transport)
    by = {x["program_number"]: x for x in s["sites"]}
    assert set(by) == {"915055", "C915999"}                      # FAR is beyond the 2 km buffer
    coke = by["915055"]
    assert coke["in_bbox"] and coke["boundary"] and coke["contaminants"] == ["benzene", "coal tar"]
    assert coke["operable_units"] == ["01", "02"] and coke["controls"] == ["Deed Restriction"]
    assert coke["class_meaning"] == "significant threat"
    assert not by["C915999"]["in_bbox"] and 300 < by["C915999"]["outside_m"] < 500
    assert s["evidence"] == "REGULATORY" and s["counts"] == {"in_bbox": 1, "in_buffer": 1, "boundaries": 1}
    b = s["boundaries"][0]
    assert b["kind"] == "remediation site boundary" and b["program"] == "State Superfund Program"
    assert b["area_m2_in_model"] > 1000 and b["clip"]
    assert "application" not in json.dumps(s["boundaries"])
