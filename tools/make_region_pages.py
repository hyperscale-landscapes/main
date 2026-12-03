"""Write the New York page, web/new-york/index.html, from web/scotland/index.html.

The New York sites have their own page. It is the Scotland page with a few
changes, made here so the two cannot drift apart: edit web/scotland/index.html, then
run

    python tools/make_region_pages.py

tests/web/region-pages.test.mjs fails if the committed page differs from what
this script writes.

Both tool pages live one folder down (web/index.html is the home page) but
run the same code and data: a <base href="../"> makes every relative address (scripts, the import map,
data/, img/) resolve from web/. Its <html data-region="US-NY">
tells web/js/app.js to list only New York sites and start the map and the
place search in New York, and its text is in American spelling (data/i18n/en-US-spelling.json; web/js/spelling.js
does the same for text the scripts add). The release gate still applies: New York sites are
dev_only, so the page lists them only with ?dev=1.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"
SRC = WEB / "scotland" / "index.html"
OUT = WEB / "new-york" / "index.html"

SPELLING = WEB.parent / "data" / "i18n" / "en-US-spelling.json"

NOTE = ("<!-- Generated from web/scotland/index.html by tools/make_region_pages.py: edit that file and rerun the script, "
        "not this one. -->\n")

# (text in web/scotland/index.html, replacement); each must occur exactly once.
SWAPS = [
    ('<html lang="en-GB" data-region="GB-SCT">', '<html lang="en-US" data-region="US-NY">'),
    ("<title>Hyperscale Landscapes: Scotland</title>", "<title>Hyperscale Landscapes: New York</title>"),
    ('<a class="skip" href="scotland/#main">', '<a class="skip" href="new-york/#main">'),
    ("<h1>Scotland</h1>", '<h1>New York <span class="status-badge">In development</span></h1>'),
    ('<span class="nb">of Hyperscale AI Data Centres.</span></p>\n',
     '<span class="nb">of Hyperscale AI Data Centres.</span></p>\n'
     '  <p class="region-nav" id="region-pages">Other regions: <a href="scotland/">Scotland</a></p>\n'),
    ('content="Make and print landscape models of hyperscale AI data centres in Scotland.',
     'content="Make and print landscape models of hyperscale AI data centres in New York.'),
    ('<legend data-i18n="pick.sites"></legend>', "<legend>New York hyperscale data centre sites</legend>"),
    ('<p class="hint" data-i18n="pick.sites.help"></p>',
     '<p class="hint">Large loads in the NYISO interconnection queue, with planning records and local reporting. '
     "Each site's sources are listed when you choose it.</p>"),
    ('          <p class="hint"><a href="https://www.google.com/maps/d/viewer?mid=1iGmWc4tSHrLNwDRCFz86dLgBFWWw-Kg" '
     'rel="noopener" target="_blank" data-i18n="pick.sites.aprs"></a></p>\n', ""),
]


def to_us(text: str, lst: dict) -> str:
    """British to American spelling (same rules as web/js/spelling.js); protected names stay as written."""
    keep: list[str] = []
    for p in lst.get("protect", []):
        while p in text:
            keep.append(p)
            text = text.replace(p, f"\x00{len(keep) - 1}\x00", 1)
    words = lst["words"]

    def swap(m: re.Match) -> str:
        w = m.group(0)
        us = words[w.lower()]
        if len(w) > 1 and w == w.upper():
            return us.upper()
        return us[0].upper() + us[1:] if w[0].isupper() else us

    text = re.sub(r"\b(" + "|".join(words) + r")\b", swap, text, flags=re.I)
    return re.sub(r"\x00(\d+)\x00", lambda m: keep[int(m.group(1))], text)


def americanise(html: str) -> str:
    """American spelling in the page's text (not tags, attributes, scripts or styles), its title and description."""
    lst = json.loads(SPELLING.read_text())
    out, skip = [], False
    for part in re.split(r"(<[^>]+>)", html):
        if part.startswith("<"):
            tag = part[1:].split()[0].rstrip(">").lower() if len(part) > 2 else ""
            if tag in ("script", "style"):
                skip = True
            elif tag in ("/script", "/style"):
                skip = False
            if tag == "meta" and 'name="description"' in part:
                part = re.sub(r'content="([^"]*)"', lambda m: f'content="{to_us(m.group(1), lst)}"', part)
            out.append(part)
        else:
            out.append(part if skip else to_us(part, lst))
    return "".join(out)


def render(src: str) -> str:
    out = src
    for a, b in SWAPS:
        n = out.count(a)
        if n != 1:
            raise SystemExit(f"make_region_pages: expected one {a[:60]!r} in web/scotland/index.html, found {n}")
        out = out.replace(a, b)
    out = americanise(out)                     # the New York page is in US English
    head, rest = out.split("\n", 1)            # keep <!doctype html> first
    return f"{head}\n{NOTE}{rest}"


def main() -> int:
    text = render(SRC.read_text())
    if "--check" in sys.argv:
        ok = OUT.exists() and OUT.read_text() == text
        print("web/new-york/index.html is up to date" if ok else "web/new-york/index.html is out of date: run tools/make_region_pages.py")
        return 0 if ok else 1
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(text)
    print(f"wrote {OUT.relative_to(WEB.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
