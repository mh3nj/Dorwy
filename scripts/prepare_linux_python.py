#!/usr/bin/env python3
"""Install the pinned standalone Python runtime and backend dependencies for Linux bundles."""

from __future__ import annotations

import hashlib
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESOURCE_ROOT = ROOT / "src-tauri" / "resources"
PYTHON_ROOT = RESOURCE_ROOT / "python"
ARCHIVE_NAME = (
    "cpython-3.11.18+20261215-x86_64-unknown-linux-gnu-install_only.tar.gz"
)
ARCHIVE_URL = (
    "https://github.com/astral-sh/python-build-standalone/releases/download/"
    "20261215/cpython-3.11.18%2B20261215-x86_64-unknown-linux-gnu-install_only.tar.gz"
)
ARCHIVE_SHA256 = "ef9f5f57239a37e2b2cb0d8b46224e0d42726a6cf052eb66031674138bc35388"


def main() -> int:
    if sys.platform != "linux" or platform.machine() not in {"x86_64", "amd64"}:
        print("error: the bundled Linux runtime is available for x86_64 Linux only", file=sys.stderr)
        return 1

    RESOURCE_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dorwy-python-") as temp_dir:
        temp = Path(temp_dir)
        archive = temp / ARCHIVE_NAME
        urllib.request.urlretrieve(ARCHIVE_URL, archive)

        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        if digest != ARCHIVE_SHA256:
            print("error: standalone Python archive SHA-256 does not match", file=sys.stderr)
            return 1

        subprocess.run(["tar", "-xzf", str(archive), "-C", str(temp)], check=True)
        extracted_python = temp / "python"
        interpreter = extracted_python / "bin" / "python3"
        if not interpreter.is_file():
            print("error: standalone Python archive did not contain python/bin/python3", file=sys.stderr)
            return 1

        if PYTHON_ROOT.exists():
            shutil.rmtree(PYTHON_ROOT)
        shutil.copytree(extracted_python, PYTHON_ROOT, symlinks=True)

    interpreter = PYTHON_ROOT / "bin" / "python3"
    site_packages = PYTHON_ROOT / "lib" / "python3.11" / "site-packages"
    subprocess.run(
        [
            str(interpreter),
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--no-warn-script-location",
            "--target",
            str(site_packages),
            "-r",
            str(ROOT / "backend" / "requirements.txt"),
        ],
        check=True,
    )

    launcher = PYTHON_ROOT / "dorwy_cli.py"
    launcher.write_text(
        "import sys\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))\n"
        "from dorwy.cli import main\n"
        "if __name__ == '__main__':\n"
        "    raise SystemExit(main())\n",
        encoding="utf-8",
    )

    subprocess.run(
        [
            str(interpreter),
            "-c",
            "import PIL, mutagen, send2trash; "
            f"import sys; sys.path.insert(0, {str(RESOURCE_ROOT / 'backend')!r}); "
            "import dorwy.cli",
        ],
        check=True,
    )
    print(f"prepared bundled Linux Python runtime at {PYTHON_ROOT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
