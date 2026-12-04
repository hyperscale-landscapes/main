"""US-NY brief, Stage 3: EPA TRI (REPORTED), from a synthetic Basic Data File
in the real column layout: Form R quantities by medium, Form A kept without
a quantity, pounds converted to kilograms and labelled, the 2 km buffer, and
no individual's name."""
import csv
import io
import json

import pytest

from hyperscale_landscapes.providers import tri

COLS = ["1. YEAR", "2. TRIFD", "3. FRS ID", "4. FACILITY NAME", "5. STREET ADDRESS", "6. CITY", "7. COUNTY", "8. ST",
        "12. LATITUDE", "13. LONGITUDE", "15. PARENT CO NAME", "21. FEDERAL FACILITY", "23. INDUSTRY SECTOR",
        "30. PRIMARY NAICS", "37. CHEMICAL", "49. FORM TYPE", "50. UNIT OF MEASURE", "51. 5.1 - FUGITIVE AIR",
        "52. 5.2 - STACK AIR", "53. 5.3 - WATER", "65. ON-SITE RELEASE TOTAL", "68. POTW - TOTAL TRANSFERS",
        "88. OFF-SITE RELEASE TOTAL"]
BB = {"min_lat": 42.975, "max_lat": 42.989, "min_lon": -78.946, "max_lon": -78.907}


def csv_text(rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(COLS)
    for r in rows:
        w.writerow([r.get(c.split(". ", 1)[1], "") for c in COLS])
    return buf.getvalue()


def row(fid, lat, lon, chem, form="R", unit="Pounds", **q):
    return {"YEAR": 2024, "TRIFD": fid, "FRS ID": "110000000001", "FACILITY NAME": f"Works {fid}",
            "STREET ADDRESS": "1 River Rd", "CITY": "Tonawanda", "COUNTY": "ERIE", "ST": "NY",
            "LATITUDE": lat, "LONGITUDE": lon, "PARENT CO NAME": "Parent Co", "FEDERAL FACILITY": "NO",
            "INDUSTRY SECTOR": "Chemicals", "PRIMARY NAICS": "325199", "CHEMICAL": chem, "FORM TYPE": form,
            "UNIT OF MEASURE": unit, **{k.replace("_", " "): v for k, v in q.items()}}


@pytest.fixture
def years():
    rows = [
        row("IN1", 42.982, -78.93, "Ammonia", **{"5.2 - STACK AIR": "1000", "5.3 - WATER": "10"}),
        row("IN1", 42.982, -78.93, "Dioxin and dioxin-like compounds", unit="Grams", **{"5.2 - STACK AIR": "0.5"}),
        row("IN1", 42.982, -78.93, "Toluene", form="A"),
        row("NEAR", 42.995, -78.93, "Methanol", **{"5.1 - FUGITIVE AIR": "200", "POTW - TOTAL TRANSFERS": "50"}),
        row("FAR", 43.10, -78.93, "Lead", **{"5.2 - STACK AIR": "5"}),        # ~12 km north: outside the buffer
        row("NOPOS", "", "", "Lead", **{"5.2 - STACK AIR": "5"}),
    ]
    facs, rs = tri.parse(csv_text(rows), 2024)
    return {2024: {"file": {"url": "x", "retrieved": "2026-12-03"}, "facilities": facs, "rows": rs}}


def test_media_units_and_form_a(years):
    sec = tri.section(BB, years)
    f = {x["trifd"]: x for x in sec["facilities"]}
    assert set(f) == {"IN1", "NEAR"} and f["IN1"]["in_bbox"] and not f["NEAR"]["in_bbox"]
    rel = {(r[1], r[2]): r for r in f["IN1"]["releases"]}
    amm = rel[("Air (stack)", "Ammonia")]
    assert amm[3] == "R" and amm[4] == 1000 and amm[5] == "lb" and amm[6] == pytest.approx(453.59237)
    assert rel[("Water", "Ammonia")][6] == pytest.approx(4.5359237)
    assert rel[("Air (stack)", "Dioxin and dioxin-like compounds")][5:] == ["g", 0.0005]
    a = rel[(None, "Toluene")]
    assert a[3] == "A" and a[4] is None and a[6] is None            # Form A: no quantity, never a zero
    assert ("Transfer to sewage works (POTW)", "Methanol") in {(r[1], r[2]) for r in f["NEAR"]["releases"]}
    assert sec["evidence"] == "REPORTED" and sec["counts"]["rows_by_form"] == {"R": 5, "A": 1}
    assert sec["unit_conversions"]["quantity_kg"].startswith("converted from")
    assert "not a zero" in sec["caveat"] and "public domain" in sec["attribution"]


def test_no_contact_or_personal_fields(years):
    s = json.dumps(tri.section(BB, years)).lower()
    assert "contact" not in s and "email" not in s and "phone" not in s
