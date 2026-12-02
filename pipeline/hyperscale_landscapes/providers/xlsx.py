"""A minimal .xlsx reader (standard library only), for the SEPA SPRI
full-data workbooks. Reads cell values as text (shared strings, inline
strings and numbers); no formulas, styles or dates. Enough for tabular
sheets with one header row, without adding a spreadsheet dependency.
"""
from __future__ import annotations

import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
       "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
_T = "{%s}t" % _NS["m"]


def _col(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_sheets(path: Path | str) -> dict[str, list[list[str | None]]]:
    """Every sheet as a list of rows (lists of cell text, None for empty)."""
    z = zipfile.ZipFile(path)
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", _NS):
            shared.append("".join(t.text or "" for t in si.iter(_T)))
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    out = {}
    for s in wb.find("m:sheets", _NS):
        target = rels[s.get("{%s}id" % _NS["r"])].lstrip("/")
        target = target if target.startswith("xl/") else "xl/" + target
        rows = []
        for r in ET.fromstring(z.read(target)).find("m:sheetData", _NS).findall("m:row", _NS):
            row: list[str | None] = []
            for c in r.findall("m:c", _NS):
                i = _col(c.get("r"))
                v, t = c.find("m:v", _NS), c.get("t")
                if v is None:
                    inline = c.find("m:is", _NS)
                    val = "".join(x.text or "" for x in inline.iter(_T)) if inline is not None else None
                else:
                    val = shared[int(v.text)] if t == "s" else v.text
                row.extend([None] * (i + 1 - len(row)))
                row[i] = val
            rows.append(row)
        out[s.get("name")] = rows
    return out


def records(rows: list[list[str | None]]) -> list[dict[str, str | None]]:
    """Rows under a header row, as dicts keyed by the header text (stripped)."""
    if not rows:
        return []
    head = [(h or "").strip() for h in rows[0]]
    return [{h: (r[i] if i < len(r) else None) for i, h in enumerate(head) if h} for r in rows[1:] if any(r)]
