"""Offline viewer from a Python build: the same single-file HTML viewer the
web app downloads (web/viewer.html + web/js/viewer/main.js and the shared
scene/studio/caption modules), filled with the full-resolution meshes.

Needs a repository checkout (it reads web/) and Pillow (for the land-cover
drape).
"""
from __future__ import annotations

import base64
import gzip
import json
import re
import time
from pathlib import Path

import numpy as np

from ..paths import data_dir

# The modules packed into the viewer are read from the web app's exporter
# (web/js/export/viewer.js, `export const MODULES = {...}`), so the two builds
# cannot drift apart: a hand-kept copy here fell behind once and the Python
# viewer stopped loading.
_MODULES_BLOCK = re.compile(r"export const MODULES = \{(.*?)\n\};", re.S)
_MODULE_ROW = re.compile(r"""^\s*(?:'([^']+)'|"([^"]+)"|([A-Za-z_$][\w$]*))\s*:\s*['"]([^'"]+)['"]""", re.M)
_RELATIVE_IMPORT = re.compile(r"""(\bfrom\s*|\bimport\s*)(['"])(\.{1,2}/[^'"]+)\2""")


def modules(w: Path | None = None) -> dict[str, str]:
    """Import-map name -> file under web/, as the web app's exporter lists them."""
    w = w or web_dir()
    m = _MODULES_BLOCK.search((w / "js/export/viewer.js").read_text())
    if not m:
        raise RuntimeError("offline viewer: MODULES not found in web/js/export/viewer.js")
    rows = {(a or b or c): path for a, b, c, path in _MODULE_ROW.findall(m.group(1))}
    if "three" not in rows or "hl/scene" not in rows:
        raise RuntimeError("offline viewer: could not read MODULES from web/js/export/viewer.js")
    return rows


def rewrite(text: str, rel: str, key_of: dict[str, str]) -> str:
    """Point each relative import at its import-map name (relative imports
    cannot resolve from a data: URL). Same rule as rewrite() in the web
    exporter: an import of a file that is not packed is an error."""
    folder = rel.split("/")[:-1]

    def sub(m):
        kw, q, spec = m.groups()
        parts = list(folder)
        for seg in spec.split("/"):
            if seg == "..":
                parts.pop()
            elif seg != ".":
                parts.append(seg)
        key = key_of.get("/".join(parts))
        if key is None:
            raise RuntimeError(f"offline viewer: {rel} imports {spec}, which is not packed")
        return f"{kw}{q}{key}{q}"
    return _RELATIVE_IMPORT.sub(sub, text)

# Keep in step with LANDCOVER_COLOURS in web/js/scene/scene.js.
LANDCOVER_COLOURS = {
    "landuse:farmland": "#C9C08A", "landuse:meadow": "#B5C98A", "landuse:grass": "#B5C98A",
    "landuse:forest": "#6E8B5A", "natural:wood": "#6E8B5A", "natural:scrub": "#8FA06A",
    "natural:heath": "#A8937A", "natural:moor": "#A8937A", "natural:grassland": "#B5C98A",
    "natural:wetland": "#94A9A0", "landuse:residential": "#CFC6B8", "landuse:farmyard": "#C2B49A",
    "landuse:cemetery": "#A9B898", "landuse:allotments": "#B9C08A", "landuse:recreation_ground": "#B5C98A",
    "landuse:commercial": "#C8BFC0", "landuse:retail": "#C8BFC0", "landuse:railway": "#BDB5AA",
    "natural:bare_rock": "#B3ADA4", "natural:scree": "#B3ADA4",
}
LAND_BASE = "#BDB08E"


def web_dir() -> Path:
    d = data_dir().parent / "web"
    if not (d / "viewer.html").exists():
        raise FileNotFoundError("The offline viewer needs a repository checkout (web/viewer.html not found)")
    return d


def _data_url(text: str) -> str:
    return "data:text/javascript;base64," + base64.b64encode(text.encode()).decode()


def landcover_drape(features, bbox, width_px=2048):
    """Land-cover colours as a JPEG data URL covering the model area, north up."""
    from io import BytesIO
    from PIL import Image, ImageDraw
    import math
    mid = (bbox["min_lat"] + bbox["max_lat"]) / 2
    w_m = (bbox["max_lon"] - bbox["min_lon"]) * 111_320 * math.cos(math.radians(mid))
    h_m = (bbox["max_lat"] - bbox["min_lat"]) * 111_320
    H = max(1, round(width_px * h_m / w_m))
    img = Image.new("RGB", (width_px, H), LAND_BASE)
    d = ImageDraw.Draw(img)
    px = lambda lon, lat: ((lon - bbox["min_lon"]) / (bbox["max_lon"] - bbox["min_lon"]) * width_px,  # noqa: E731
                           (bbox["max_lat"] - lat) / (bbox["max_lat"] - bbox["min_lat"]) * H)
    order = ["landuse:residential", "landuse:farmland", "landuse:meadow", "landuse:grass"]
    fs = [f for f in features if f["layer"] == "landcover" and f["kind"] in LANDCOVER_COLOURS]
    fs.sort(key=lambda f: -order.index(f["kind"]) if f["kind"] in order else 1)
    for f in fs:
        g = f["geometry"]
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"] if g["type"] == "MultiPolygon" else []
        for rings in polys:
            d.polygon([px(*p) for p in rings[0]], fill=LANDCOVER_COLOURS[f["kind"]])
            for hole in rings[1:]:
                d.polygon([px(*p) for p in hole], fill=LAND_BASE)
    buf = BytesIO(); img.save(buf, "JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def write_viewer(path, *, layer_meshes: dict, opts, preset: dict, features,
                 sources_text: str, disclosure: str, report: dict) -> int:
    from ..paths import load_layers
    layers_meta = load_layers()
    parts, layout, ids, offset = [], {}, [], 0

    def add(key, arr, typ):
        nonlocal offset
        b = arr.tobytes()
        layout[key] = [offset, len(b), typ]; parts.append(b); offset += len(b)

    for lid, m in layer_meshes.items():
        if m is None or not len(m.faces):
            continue
        ids.append(lid)
        add(f"{lid}_p", np.asarray(m.vertices, dtype=np.float32), "float32")
        add(f"{lid}_i", np.asarray(m.faces, dtype=np.uint32), "uint32")
    geom = base64.b64encode(gzip.compress(b"".join(parts), 9)).decode()

    terrain = layer_meshes["terrain"]
    ext = np.asarray(terrain.vertices).max(axis=0)
    name = opts.name or "Terrain model"
    lt = time.localtime(); date = f"{lt.tm_mday} {time.strftime('%B %Y', lt)}"
    caption = {"title": name, "disclosure": disclosure, "sources": sources_text,
               "footer": f"Made {date} with Hyperscale Landscapes",
               "top": f"{name} · {disclosure} · {sources_text.split(';')[0]} and others · {date}"}
    shown = [l for l in ["terrain", "water", "buildings", "roads", "rail", "power", "residues", "receptors"] if l in ids]
    colours = {k: v["colour_screen"] for k, v in layers_meta.items()}
    print_colours = {l: o["colour"] for o in preset["objects"] for l in o["layers"]}
    bb = {"min_lat": opts.min_lat, "max_lat": opts.max_lat, "min_lon": opts.min_lon, "max_lon": opts.max_lon}
    D = {
        "schema": "hyperscale-landscapes/viewer@1", "layers": ids, "layout": layout, "geom": geom,
        "grid": {"Wmm": float(ext[0]), "Hmm": float(ext[1])},
        "colours": colours, "printColours": print_colours,
        "legend": [{"id": l, "name": layers_meta[l]["name"], "colour": layers_meta[l]["colour_screen"],
                    "why": layers_meta[l]["why"]} for l in shown],
        "caption": caption, "zExag": opts.z_exag,
        "sub": (f"{opts.min_lat:.3f}–{opts.max_lat:.3f}°N, {abs(opts.max_lon):.3f}–{abs(opts.min_lon):.3f}°W · "
                f"from the {opts.print_size:g} mm print model (full resolution)"),
        "slug": "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-") or "terrain",
        "alt": (f"Oblique 3D view of a terrain model of {name}. {disclosure}. "
                f"Shows {report.get('buildings', 0)} buildings."),
        "drape": landcover_drape(features or [], bb),
        "drapeKind": "landcover",
    }
    w = web_dir()
    # Interface strings (legend notes, layer names) as the web app packs them;
    # the viewer falls back to the key for any string missing here.
    strings = w / "data/i18n/en-GB.json"
    D["text"] = json.loads(strings.read_text()) if strings.exists() else {}
    mods = modules(w)
    key_of = {rel: spec for spec, rel in mods.items()}
    imports = {spec: _data_url(rewrite((w / rel).read_text(), rel, key_of)) for spec, rel in mods.items()}
    html = (w / "viewer.html").read_text()
    faces = "".join(
        '@font-face{font-family:"Inter";font-weight:%d;src:url(data:font/woff2;base64,%s) format("woff2")}'
        % (wt, base64.b64encode((w / f"vendor/fonts/inter-latin-{wt}.woff2").read_bytes()).decode())
        for wt in (400, 700))
    html = html.replace("<!--FONTS-->", f"<style>{faces}</style>")
    html = html.replace("<!--IMPORTMAP-->", f'<script type="importmap">{json.dumps({"imports": imports})}</script>')
    html = html.replace("<!--DATA-->", '<script id="terrain-data" type="application/json">'
                        + json.dumps(D, ensure_ascii=False).replace("<", "\\u003c") + "</script>")
    html = html.replace("<!--MAIN-->", '<script type="module">\n' + (w / "js/viewer/main.js").read_text() + "\n</script>")
    Path(path).write_text(html, encoding="utf-8")
    return Path(path).stat().st_size
