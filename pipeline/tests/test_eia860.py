"""US-NY brief, Stage 3: EIA-860 power plants (REPORTED), from synthetic
sheets in EIA's layout: operable, proposed, retired and cancelled
generators, plants retired whole added from EIA-860M's Retired tab with
their source marked, the buffer, and no utility (respondent) names."""
import json

import pytest

from hyperscale_landscapes.providers import eia860 as E

BB = {"min_lat": 42.595, "max_lat": 42.609, "min_lon": -76.655, "max_lon": -76.616}
PLANT_HEAD = ["Utility ID", "Utility Name", "Plant Code", "Plant Name", "Street Address", "City", "State", "Zip",
              "County", "Latitude", "Longitude", "Sector Name", "Name of Water Source", "Grid Voltage (kV)",
              "Grid Voltage 2 (kV)", "Grid Voltage 3 (kV)"]
GEN_HEAD = ["Utility ID", "Utility Name", "Plant Code", "Plant Name", "State", "County", "Generator ID", "Technology",
            "Nameplate Capacity (MW)", "Status", "Operating Year", "Effective Year", "Current Year", "Retirement Year",
            "Planned Retirement Year", "Energy Source 1"]
M_HEAD = ["Entity ID", "Entity Name", "Plant ID", "Plant Name", "Plant State", "County", "Sector", "Generator ID",
          "Nameplate Capacity (MW)", "Technology", "Energy Source Code", "Operating Year", "Retirement Year",
          "Latitude", "Longitude"]


def sheet(head, rows):
    return [["title"], head] + [[r.get(h) for h in head] for r in rows]


@pytest.fixture
def data():
    plants = sheet(PLANT_HEAD, [
        {"Utility Name": "A Private Person", "Plant Code": 10, "Plant Name": "Lake Solar", "State": "NY",
         "County": "Tompkins", "Latitude": 42.60, "Longitude": -76.63, "Sector Name": "IPP Non-CHP",
         "Grid Voltage (kV)": 13.2},
        {"Plant Code": 11, "Plant Name": "Far Plant", "State": "NY", "Latitude": 43.5, "Longitude": -76.63},
        {"Plant Code": 12, "Plant Name": "Other State", "State": "PA", "Latitude": 42.60, "Longitude": -76.63}])
    gens = {"Operable": sheet(GEN_HEAD, [{"Plant Code": 10, "State": "NY", "Generator ID": "PV1", "Technology": "Solar Photovoltaic",
                                          "Nameplate Capacity (MW)": 5, "Status": "OP", "Operating Year": 2021,
                                          "Energy Source 1": "SUN", "Utility Name": "A Private Person"}]),
            "Proposed": sheet(GEN_HEAD, [{"Plant Code": 10, "State": "NY", "Generator ID": "BA1", "Technology": "Batteries",
                                          "Nameplate Capacity (MW)": 2, "Status": "P", "Effective Year": 2027}]),
            "Retired and Canceled": sheet(GEN_HEAD, [{"Plant Code": 10, "State": "NY", "Generator ID": "X", "Technology": "Batteries",
                                                      "Nameplate Capacity (MW)": 1, "Status": "CN"}])}
    p = E.parse(plants, gens)
    retired = [["title"], M_HEAD] + [[r.get(h) for h in M_HEAD] for r in [
        {"Entity Name": "Cayuga Operating Company, LLC", "Plant ID": "2535", "Plant Name": "Cayuga Operating Company",
         "Plant State": "NY", "County": "Tompkins", "Sector": "IPP Non-CHP", "Generator ID": "1",
         "Nameplate Capacity (MW)": "155.3", "Technology": "Conventional Steam Coal", "Energy Source Code": "BIT",
         "Operating Year": "1955", "Retirement Year": "2019", "Latitude": "42.6028", "Longitude": "-76.6336"},
        {"Plant ID": "2535", "Plant Name": "Cayuga Operating Company", "Plant State": "NY", "Generator ID": "2",
         "Nameplate Capacity (MW)": "167.2", "Technology": "Conventional Steam Coal", "Operating Year": "1958",
         "Retirement Year": "2019", "Latitude": "42.6028", "Longitude": "-76.6336"},
        {"Plant ID": "10", "Plant Name": "Lake Solar", "Plant State": "NY", "Generator ID": "OLD",     # in 860 already
         "Nameplate Capacity (MW)": "1", "Retirement Year": "2010"}]]
    n = E.add_retired_860m(p, retired)
    return {"file": {"url": "x"}, "file_860m": {"url": "y", "plants_added": n}, "plants": p}


def test_generators_by_status_and_retired_plants_from_860m(data):
    assert data["file_860m"]["plants_added"] == 1
    s = E.section(BB, data)
    by = {p["plant_code"]: p for p in s["plants"]}
    assert set(by) == {"10", "2535"}
    assert by["10"]["nameplate_mw"] == {"cancelled": 1.0, "operable": 5.0, "proposed": 2.0}
    assert by["10"]["source"] == "EIA-860 2025" and by["10"]["grid_kv"] == [13.2]
    cay = by["2535"]
    assert cay["source"].startswith("EIA-860M") and cay["in_bbox"]
    assert cay["nameplate_mw"] == {"retired or cancelled": 322.5}
    assert [(g[0], g[6], g[7]) for g in cay["generators"]] == [("1", 1955, 2019), ("2", 1958, 2019)]
    assert s["evidence"] == "REPORTED"


def test_no_respondent_names(data):
    s = json.dumps(E.section(BB, data))
    assert "Private Person" not in s and "Cayuga Operating Company, LLC" not in s
