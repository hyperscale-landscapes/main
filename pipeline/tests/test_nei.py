"""US-NY brief, Stage 3: EPA NEI 2023 (INVENTORY), from synthetic national
zips in NEI's layout (a preamble, then the header): the New York extract,
each facility row's basis (reported / EPA estimate / mixed), unit
conversion, the buffer, county CAP totals by sector, and no grid."""
import csv
import io
import zipfile

import pytest

from hyperscale_landscapes.providers import nei

FAC_HEAD = ["epa region code", "state", "fips state code", "tribal name", "fips code", "county", "eis facility id",
            "program system code", "agency facility id", "tri facility id", "company name", "site name",
            "primary naics code", "primary naics description", "facility source type", "site latitude",
            "site longitude", "address", "city", "zip code", "postal abbreviation", "reporting period",
            "emissions operating type", "pollutant code", "pollutant desc", "pollutant type(s)", "hap type",
            "total emissions", "emissions uom", "data set", "source data set list"]
CTY_HEAD = ["epa region code", "state", "fips state code", "tribal name", "fips code", "county", "sector",
            "reporting period", "emissions operating type", "pollutant code", "pollutant desc", "pollutant type(s)",
            "hap type", "total emissions", "emissions uom", "data set"]
BB = {"min_lat": 42.975, "max_lat": 42.989, "min_lon": -78.946, "max_lon": -78.907}


def nat_zip(path, member, head, rows):
    buf = io.StringIO()
    buf.write("Report Type: test\nData Set: 2023NEI\n\n")
    w = csv.writer(buf)
    w.writerow(head)
    for r in rows:
        w.writerow([r.get(h, "") for h in head])
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("criteria.txt", "criteria")
        z.writestr(member, buf.getvalue())


def fac(fid, st, lat, lon, code, q, uom, src, ptype="CAP"):
    return {"state": st, "postal abbreviation": st, "county": "Erie", "eis facility id": fid, "site name": f"Site {fid}",
            "company name": "Co", "site latitude": lat, "site longitude": lon, "pollutant code": code,
            "pollutant desc": code, "pollutant type(s)": ptype, "total emissions": q, "emissions uom": uom,
            "source data set list": src, "primary naics description": "Chemicals"}


@pytest.fixture
def data(tmp_path, monkeypatch):
    c = tmp_path / "nei"
    c.mkdir()
    nat_zip(c / nei.FACILITY_ZIP, "emis_sum_fac_1.csv", FAC_HEAD, [
        fac("1", "NY", 42.982, -78.93, "NOX", 2, "TON", "2023NY_PT"),
        fac("1", "NY", 42.982, -78.93, "7439921", 10, "LB", "2023EPA_HAPAug-PMAug", "HAP"),
        fac("1", "NY", 42.982, -78.93, "PM25-PRI", 1, "TON", "2023NY_PT, 2023EPA_PMAug"),
        fac("2", "NY", 43.2, -78.93, "NOX", 9, "TON", "2023NY_PT"),            # far: outside the buffer
        fac("3", "PA", 42.982, -78.93, "NOX", 9, "TON", "2023PA_PT"),          # another state: never extracted
    ])
    nat_zip(c / nei.COUNTY_ZIP, "esg_cty_sector_1.csv", CTY_HEAD, [
        {"state": "NY", "county": "Erie", "sector": "Mobile - On-Road", "pollutant code": "NOX", "pollutant desc": "Nitrogen Oxides",
         "pollutant type(s)": "CAP", "total emissions": 1000, "emissions uom": "TON"},
        {"state": "NY", "county": "Erie", "sector": "Mobile - On-Road", "pollutant code": "71432", "pollutant desc": "Benzene",
         "pollutant type(s)": "HAP", "total emissions": 5, "emissions uom": "TON"},
        {"state": "NY", "county": "Niagara", "sector": "Mobile - On-Road", "pollutant code": "NOX", "pollutant desc": "Nitrogen Oxides",
         "pollutant type(s)": "CAP", "total emissions": 500, "emissions uom": "TON"},
    ])
    # the downloads are "already cached"
    monkeypatch.setattr(nei, "cached_file", lambda url, dest, label, timeout=0: {"url": url, "file": dest.name})
    return nei.load(tmp_path)


def test_new_york_rows_only_are_extracted(data):
    assert {r["eis facility id"] for r in data["facility_rows"]} == {"1", "2"}
    assert {r["county"] for r in data["county_rows"]} == {"Erie", "Niagara"}


def test_facility_rows_carry_their_basis_and_converted_units(data):
    s = nei.section(BB, ["Erie"], data)
    assert [f["eis_id"] for f in s["facilities"]] == ["1"] and s["facilities"][0]["in_bbox"]
    em = {r[0]: r for r in s["facilities"][0]["emissions"]}
    assert em["NOX"][3:] == [2.0, "TON", pytest.approx(1814.3695), "reported"]
    assert em["7439921"][6] == "EPA estimate" and em["7439921"][5] == pytest.approx(4.5359)
    assert em["PM25-PRI"][6] == "mixed"
    assert s["counts"]["rows_by_basis"] == {"reported": 1, "EPA estimate": 1, "mixed": 1}
    assert s["evidence"] == "INVENTORY" and s["gridded"] is False
    assert s["unit_conversions"]["quantity_kg"].startswith("converted from")


def test_county_totals_are_caps_by_sector_for_the_named_county(data):
    s = nei.section(BB, ["Erie County"], data)
    assert list(s["counties"]) == ["Erie"]
    assert s["counties"]["Erie"] == [["Mobile - On-Road", "NOX", "Nitrogen Oxides", 1000.0, "TON", 907184.7]]


def test_basis_classification():
    assert nei.basis("2023NY_PT") == "reported" and nei.basis("2023EPA_X") == "EPA estimate"
    assert nei.basis("2023NY_PT, 2023EPA_X") == "mixed" and nei.basis("") == "unknown"
