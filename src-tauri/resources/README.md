# Bundle resources (not in git — populated at build time)

Everything in this folder is **regenerated or prepared**, never
hand-edited source:

- `backend/` and `themes/` — copied from the repo root by
  `scripts/sync_bundle.py`, which runs automatically as part of
  `tauri build` (see `beforeBuildCommand` in `src-tauri/tauri.conf.json`).
  Never edit the copies here; edit the originals and rebuild.

- `python/` — the bundled Windows Python runtime that ships inside the
  installer so end users need no Python installed. It is CPython 3.11
  with Pillow preinstalled and a `python311._pth` path-configuration
  file that makes it fully isolated from whatever Python the machine
  has. Rebuild it from a clean python.org 3.11 install if it is ever
  missing (copy the runtime, add Pillow via its own pip, add the
  `._pth` file and the `dorwy_cli.py` launcher). It is invoked by the
  Rust shell in packaged builds through that launcher; development
  builds keep using the system `python3`.

  Linux release builds create an x86_64 CPython 3.11 runtime from the
  checksum-pinned python-build-standalone archive using
  `scripts/prepare_linux_python.py`, then install the backend requirements
  and generate the same launcher.

Everything here lands inside the installed app's `resources/`
directory, next to the backend, exactly as mapped in the `resources`
section of `src-tauri/tauri.conf.json`.
