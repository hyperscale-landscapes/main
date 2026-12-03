"""US-NY brief, Stage 2c/3: NYS tax parcels with a fake service that returns
owner fields anyway: owner fields are absent from the cache and the output,
only allow-listed fields are requested, a non-public county is flagged, and
parcels are never captioned as an application boundary."""
import json
import urllib.parse

from hyperscale_landscapes.providers import ny_parcels as P

BB = {"min_lat": 43.000, "max_lat": 43.014, "min_lon": -76.300, "max_lon": -76.260}
SITE = {"model_bbox": BB, "jurisdiction": {"county": "Onondaga County"}}
PERSONAL = ("PRIMARY_OWNER", "ADD_OWNER", "MAIL_ADDR", "MAIL_CITY", "PO_BOX", "NBR_BEDROOMS", "FULL_MARKET_VAL")


def transport(seen):
    def fake(url):
        seen.append(url)
        if url.startswith(P.FOOTPRINT):
            return json.dumps({"features": [{"attributes": {"NAME": "Albany"}}, {"attributes": {"NAME": "Onondaga"}}]})
        ring = [[-76.29, 43.005], [-76.29, 43.008], [-76.285, 43.008], [-76.285, 43.005], [-76.29, 43.005]]
        attrs = {"COUNTY_NAME": "Onondaga", "PRINT_KEY": "001.-03-32.0", "SWIS_PRINT_KEY_ID": "314689001.-03-32.0",
                 "PROP_CLASS": "340", "ACRES": 12.5, "PRIMARY_OWNER": "Jane Doe", "ADD_OWNER": "John Doe",
                 "MAIL_ADDR": "1 Elm St", "MAIL_CITY": "Baldwinsville", "PO_BOX": "9", "NBR_BEDROOMS": 3,
                 "FULL_MARKET_VAL": 250000}
        return json.dumps({"fields": [{"name": k} for k in attrs],
                           "features": [{"attributes": attrs, "geometry": {"rings": [ring]}}]})
    return fake


def test_owner_fields_absent_from_cache_and_output(tmp_path):
    seen = []
    r = P.fetch(SITE, tmp_path, transport(seen), print_keys=["001.-03-32.0", "001.-03-99.0"])
    assert r["county_public"] and [p["PRINT_KEY"] for p in r["parcels"]] == ["001.-03-32.0"]
    assert r["missing"] == ["001.-03-99.0"]
    out = json.dumps(r)
    cache = (tmp_path / "parcels" / f"ny_parcels_{P.CACHE_VERSION}.jsonl").read_text()
    for k in PERSONAL:
        assert k not in out and k not in cache
    assert "Doe" not in out and "Doe" not in cache and "Elm" not in cache
    q = urllib.parse.parse_qs(urllib.parse.urlparse(next(u for u in seen if u.startswith(P.PARCELS))).query)
    assert set(q["outFields"][0].split(",")) == set(P.FIELDS)


def test_never_an_application_boundary(tmp_path):
    r = P.fetch(SITE, tmp_path, transport([]), print_keys=["001.-03-32.0"])
    assert r["parcels"][0]["kind"] == "tax parcel" and r["parcels"][0]["area_m2"] > 1000
    assert "not an application boundary" in r["caption"]


def test_county_not_in_public_set(tmp_path):
    seen = []
    r = P.fetch({"model_bbox": BB, "jurisdiction": {"county": "Herkimer County"}}, tmp_path, transport(seen),
                print_keys=["1"])
    assert not r["county_public"] and r["parcels"] == [] and "own GIS" in r["note"]
    assert not any(u.startswith(P.PARCELS) for u in seen)
