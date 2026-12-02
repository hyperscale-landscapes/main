"""Whole-file downloads into the data cache (SEPA SPRI workbooks, NAEI grid
zips), with a sidecar record of the URL, retrieval date, size and SHA-256 so
provenance can name exactly which file a bundle was built from. A file
already in the cache is never fetched again; delete it to refresh.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
import urllib.request
from pathlib import Path

from . import USER_AGENT, require_online

MAX_IN_FLIGHT = 8
_sem = threading.BoundedSemaphore(MAX_IN_FLIGHT)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def cached_file(url: str, dest: Path, label: str, timeout: int = 600) -> dict:
    """Download url to dest unless it is already there. Returns the record
    {url, file, retrieved, bytes, sha256}."""
    dest = Path(dest)
    meta = dest.with_name(dest.name + ".json")
    if dest.exists() and meta.exists():
        return json.loads(meta.read_text())
    require_online(label)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    last = None
    for attempt in range(5):
        try:
            with _sem, urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}),
                                              timeout=timeout) as r, open(tmp, "wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
            break
        except Exception as e:     # noqa: BLE001 - retried, then raised
            last = e
            time.sleep(min(60, 2 * 2 ** attempt))
    else:
        raise RuntimeError(f"{label}: download failed after retries: {last}")
    tmp.replace(dest)
    rec = {"url": url, "file": dest.name, "retrieved": time.strftime("%Y-%m-%d"),
           "bytes": dest.stat().st_size, "sha256": sha256_of(dest)}
    meta.write_text(json.dumps(rec, indent=1))
    return rec
