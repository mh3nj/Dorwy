#!/usr/bin/env python3
"""Stages the Python backend and theme files into src-tauri/resources/
before `tauri build` bundles them (see beforeBuildCommand in
tauri.conf.json). Kept as a real script, and run on every build, rather than a one-time copy so the packaged app can never ship a stale
engine: whatever is in backend/dorwy at build time is what ships.

The bundled Python *runtime* (resources/python/) is deliberately NOT
touched here: it is a large, prepared artifact (an isolated CPython
3.11 with Pillow preinstalled, see its python311._pth), not a copy of
anything in this repository, and rebuilding it on every build would
pointlessly slow builds down.
"""

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESOURCES = ROOT / "src-tauri" / "resources"


def sync(source: Path, destination: Path) -> None:
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination)
    # __pycache__ is per-interpreter runtime data; shipping it adds bulk
    # for no benefit (the bundled runtime writes its own anyway).
    for cache_dir in destination.rglob("__pycache__"):
        shutil.rmtree(cache_dir, ignore_errors=True)


def main() -> int:
    backend = ROOT / "backend" / "dorwy"
    themes = ROOT / "themes"
    for source in (backend, themes):
        if not source.is_dir():
            print(f"error: expected {source} to exist", file=sys.stderr)
            return 1

    sync(backend, RESOURCES / "backend" / "dorwy")
    sync(themes, RESOURCES / "themes")
    print("bundled backend + themes staged into src-tauri/resources/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
