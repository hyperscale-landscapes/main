"""The release gate for New York (US-NY brief, Stage 5).

Nothing US goes public until every item below is cleared:

  * licence: every US provider row in DATA_LICENCES.md ("US providers")
    whose status is still **to verify**;
  * 0c: the US legal basis ("Planning records and drawings: United States"),
    while its heading still says DRAFT;
  * dev_only: every US site still listed only with ?dev=1;
  * indigenous: every US site whose Indigenous record does not meet its tier
    (indigenous.release_check: tier decided by JC, and contact_status as the
    tier requires; Stage 0d).

Licence, 0c and dev_only items can be cleared by JC's sign-off in
data/release_signoffs.json ({"<item id>": {"by": "JC", "date": ..., "note": ...}}).
Indigenous items cannot: they clear only when the site record meets its tier,
since the tiered rule is JC's and the code applies only the check.

The check is enforced, not only listed: bake.add_us_sections refuses to bake
a US site that is not dev_only while its own items are open (``assert_public_ok``),
and tools/release_gate.py exits non-zero while anything is open.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import indigenous
from .paths import data_dir

US_PROVIDERS = "## US providers"
US_BASIS = "## Planning records and drawings: United States"


def repo_root() -> Path:
    return data_dir().parent


def _section(text: str, heading: str) -> tuple[str, str]:
    """(heading line, body) of the DATA_LICENCES.md section starting with ``heading``."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith(heading):
            body = []
            for line2 in lines[i + 1:]:
                if line2.startswith("## "):
                    break
                body.append(line2)
            return line, "\n".join(body)
    raise ValueError(f"DATA_LICENCES.md: no section {heading!r}")


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", re.sub(r"\*|`", "", s).lower()).strip("-")[:60]


def licence_items(text: str) -> list[dict]:
    """US provider rows whose status is still to verify."""
    _, body = _section(text, US_PROVIDERS)
    out = []
    for line in body.splitlines():
        if not line.startswith("|") or line.startswith("|---") or line.startswith("| Source"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        source, status = cells[0], cells[-1]
        if re.search(r"to verify", status, re.I):
            out.append({"id": f"licence:{_slug(source)}", "kind": "licence", "what": re.sub(r"\*\*", "", source),
                        "why": re.sub(r"\*\*", "", status)})
    return out


def basis_item(text: str) -> list[dict]:
    """The 0c decision, open while its section is marked DRAFT."""
    head, _ = _section(text, US_BASIS)
    if re.search(r"DRAFT|not decided", head, re.I):
        return [{"id": "0c", "kind": "0c", "what": "US legal basis for planning records and drawings (Stage 0c)",
                 "why": "DATA_LICENCES.md section still marked DRAFT: not signed off by JC"}]
    return []


def us_sites(sites_dir: Path) -> list[dict]:
    out = []
    for f in sorted(sites_dir.glob("*.geojson")):
        p = json.loads(f.read_text()).get("properties")
        if p and p.get("region") == "US-NY":
            out.append(p)
    return out


def site_items(props: dict) -> list[dict]:
    sid, items = props["id"], []
    if props.get("dev_only"):
        items.append({"id": f"dev_only:{sid}", "kind": "dev_only", "site": sid,
                      "what": f"{sid} is listed only with ?dev=1", "why": "dev_only is set in the site record"})
    ok, why = indigenous.site_release_check(props)
    if not ok:
        items.append({"id": f"indigenous:{sid}", "kind": "indigenous", "site": sid,
                      "what": f"{sid}: Indigenous record does not meet its tier", "why": why, "signable": False})
    return items


def signoffs(path: Path) -> dict:
    if not path.exists():
        return {}
    return {k: v for k, v in json.loads(path.read_text()).get("signed_off", {}).items()
            if isinstance(v, dict) and v.get("by") == "JC"}


def gate(root: Path | None = None) -> dict:
    """Every gate item, with ``open`` true unless cleared."""
    root = root or repo_root()
    text = (root / "DATA_LICENCES.md").read_text()
    signed = signoffs(root / "data" / "release_signoffs.json")
    items = licence_items(text) + basis_item(text)
    for p in us_sites(root / "data" / "sites"):
        items += site_items(p)
    for it in items:
        it.setdefault("signable", True)
        it["signed_off"] = signed.get(it["id"]) if it["signable"] else None
        it["open"] = not it["signed_off"]
    return {"open": [i for i in items if i["open"]], "cleared": [i for i in items if not i["open"]]}


def blocking_for(site_id: str, g: dict) -> list[dict]:
    """The open items that stop one site going public: every global item
    (licences, 0c) and the site's own, except its dev_only flag."""
    return [i for i in g["open"] if i["kind"] in ("licence", "0c")
            or (i.get("site") == site_id and i["kind"] != "dev_only")]


def assert_public_ok(props: dict, root: Path | None = None) -> None:
    """Refuse a US site that is not dev_only while the gate is open for it."""
    if props.get("region") != "US-NY" or props.get("dev_only"):
        return
    b = blocking_for(props["id"], gate(root))
    if b:
        raise SystemExit(f"{props['id']}: not dev_only, but the release gate is open: "
                         + "; ".join(f"{i['id']} ({i['why']})" for i in b))


def report(g: dict) -> str:
    lines = [f"Release gate (New York): {len(g['open'])} open, {len(g['cleared'])} cleared"]
    for kind, title in (("licence", "Licences to verify"), ("0c", "US legal basis (0c)"),
                        ("dev_only", "Sites behind DEV_ONLY"), ("indigenous", "Indigenous: tier not met (0d)")):
        rows = [i for i in g["open"] if i["kind"] == kind]
        if rows:
            lines.append(f"\n{title}:")
            lines += [f"  [ ] {i['id']}: {i['why']}" for i in rows]
    if g["cleared"]:
        lines.append("\nCleared:")
        lines += [f"  [x] {i['id']}: signed off by {i['signed_off']['by']} {i['signed_off'].get('date', '')}"
                  for i in g["cleared"]]
    return "\n".join(lines)
