"""US-NY brief, Stage 5: the release gate. The list is built from
DATA_LICENCES.md and the site records; JC's sign-offs clear licence, 0c and
dev_only items but never Indigenous ones; a public US site is refused while
its items are open; and no US site in the repository is public with the gate
open."""
import json

import pytest

from hyperscale_landscapes import release_gate as G

LICENCES = """# Data licences

## Planning records and drawings: United States (DRAFT, decision for JC; drafted 3 Dec 2026)

text

## US providers (US-NY brief, Stage 3)

| Source | Used for | Endpoint | Licence | Credit | Status |
|---|---|---|---|---|---|
| USGS **3DEP** | elevation | x | PD | USGS | federal: checked 3 Dec 2026 |
| NYS DEC **Wells** | wells | x | none | DEC | **to verify** (coded) |

## Trees
"""


def site(sid, dev_only=True, tier=None, contact="none"):
    return {"type": "Feature", "geometry": None, "properties": {
        "id": sid, "region": "US-NY", "dev_only": dev_only,
        "indigenous_context": {"tier": tier, "decided_by": "JC" if tier else None, "boundary_intersects": False,
                               "contact_status": contact, "nations": []}}}


@pytest.fixture
def root(tmp_path):
    (tmp_path / "data" / "sites").mkdir(parents=True)
    (tmp_path / "DATA_LICENCES.md").write_text(LICENCES)
    for s in (site("a"), site("b", dev_only=False, tier="C", contact="notified")):
        (tmp_path / "data" / "sites" / f"{s['properties']['id']}.geojson").write_text(json.dumps(s))
    (tmp_path / "data" / "sites" / "scot.geojson").write_text(json.dumps({"properties": {"id": "scot"}}))
    return tmp_path


def ids(items):
    return sorted(i["id"] for i in items)


def test_the_list(root):
    g = G.gate(root)
    assert ids(g["open"]) == ["0c", "dev_only:a", "indigenous:a", "licence:nys-dec-wells"]
    assert not g["cleared"]
    assert "tier not yet decided" in next(i for i in g["open"] if i["id"] == "indigenous:a")["why"]


def test_signoffs_clear_all_but_indigenous(root):
    so = {"signed_off": {k: {"by": "JC", "date": "2026-12-10"} for k in
                         ("0c", "dev_only:a", "indigenous:a", "licence:nys-dec-wells")}}
    so["signed_off"]["dev_only:a"]["by"] = "someone else"              # only JC's count
    (root / "data" / "release_signoffs.json").write_text(json.dumps(so))
    g = G.gate(root)
    assert ids(g["open"]) == ["dev_only:a", "indigenous:a"]
    assert ids(g["cleared"]) == ["0c", "licence:nys-dec-wells"]


def test_decided_basis_clears_0c(root):
    (root / "DATA_LICENCES.md").write_text(LICENCES.replace("(DRAFT, decision for JC; drafted 3 Dec 2026)",
                                                            "(decided by JC, 10 Dec 2026)"))
    assert "0c" not in ids(G.gate(root)["open"])


def test_public_site_refused_while_open(root):
    b = site("b", dev_only=False, tier="C", contact="notified")["properties"]
    with pytest.raises(SystemExit, match="licence:nys-dec-wells"):
        G.assert_public_ok(b, root)
    G.assert_public_ok(site("a")["properties"], root)                  # dev_only: allowed
    (root / "data" / "release_signoffs.json").write_text(json.dumps({"signed_off": {
        k: {"by": "JC"} for k in ("0c", "licence:nys-dec-wells")}}))
    G.assert_public_ok(b, root)                                       # tier met, globals signed off
    bad = site("c", dev_only=False, tier="C", contact="none")["properties"]
    with pytest.raises(SystemExit, match="indigenous:c"):
        (root / "data" / "sites" / "c.geojson").write_text(json.dumps({"properties": bad}))
        G.assert_public_ok(bad, root)


def test_no_us_site_in_the_repository_is_public_with_the_gate_open():
    g = G.gate()
    idx = json.loads((G.repo_root() / "data" / "sites" / "index.json").read_text())["sites"]
    for s in idx:
        if s.get("region") == "US-NY" and not s.get("dev_only"):
            assert not G.blocking_for(s["id"], g), s["id"]
    # the repository's own DATA_LICENCES.md parses: the four NY state sources are
    # listed, and since JC verified them (3 Dec 2026) none is still to verify
    _, body = G._section((G.repo_root() / "DATA_LICENCES.md").read_text(), G.US_PROVIDERS)
    assert sum(1 for line in body.splitlines() if line.startswith("| NYS ")) >= 4
    assert not [i for i in g["open"] if i["kind"] in ("licence", "0c")]
