#!/usr/bin/env python3
"""
Download pinned ES module builds of Three.js and GLTFLoader into frontend/vendor/
so zero bundler or internet connection is needed at runtime.
"""

from __future__ import annotations

import re
import sys
import urllib.request
from pathlib import Path

THREE_VERSION = "0.169.0"
BASE_URL = f"https://cdn.jsdelivr.net/npm/three@{THREE_VERSION}"

TARGETS = [
    (
        f"{BASE_URL}/build/three.module.min.js",
        "three.module.min.js",
        False,
    ),
    (
        f"{BASE_URL}/examples/jsm/loaders/GLTFLoader.js",
        "GLTFLoader.js",
        True,
    ),
    (
        f"{BASE_URL}/examples/jsm/utils/BufferGeometryUtils.js",
        "BufferGeometryUtils.js",
        True,
    ),
]


def rewrite_imports(source: str) -> str:
    """Rewrite bare 'three' and relative jsm imports to local ./three.module.min.js."""
    source = re.sub(
        r"""from\s+['"]three['"]""",
        "from './three.module.min.js'",
        source,
    )
    source = re.sub(
        r"""from\s+['"]\.\./utils/BufferGeometryUtils\.js['"]""",
        "from './BufferGeometryUtils.js'",
        source,
    )
    return source


def download_file(url: str, dest: Path, should_rewrite: bool = False) -> None:
    print(f"[download_vendor_three] Fetching {url} -> {dest}")
    req = urllib.request.Request(url, headers={"User-Agent": "IbexPlanner-Setup/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = resp.read()
    if should_rewrite:
        text = data.decode("utf-8")
        text = rewrite_imports(text)
        dest.write_text(text, encoding="utf-8")
    else:
        dest.write_bytes(data)
    print(f"  Saved {dest.name} ({dest.stat().st_size:,} bytes)")


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    vendor_dir = root / "frontend" / "vendor"
    vendor_dir.mkdir(parents=True, exist_ok=True)

    for url, filename, should_rewrite in TARGETS:
        dest = vendor_dir / filename
        try:
            download_file(url, dest, should_rewrite=should_rewrite)
        except Exception as exc:
            print(f"[ERROR] Failed to download {url}: {exc}", file=sys.stderr)
            return 1

    print("[download_vendor_three] Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
