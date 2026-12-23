# -*- coding: utf-8 -*-
"""Freeze the pricing engine so the desktop app does not need a separate Python install."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    engine = ROOT / "engine"
    command = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--name", "qingdan-engine",
        "--distpath", str(ROOT / "dist-engine"),
        "--workpath", str(ROOT / "build-engine"),
        "--specpath", str(ROOT / "build-engine"),
        "--paths", str(engine),
        "--paths", str(engine / "vendor" / "parser"),
        "--add-data", f"{engine / 'vendor'}{os.pathsep}vendor",
        "--hidden-import", "gsp_reader",
        "--hidden-import", "schema_reader",
        "--hidden-import", "gsp_blocks",
        "--hidden-import", "vendor.py3rijndael",
        "--collect-submodules", "openpyxl",
        str(engine / "cli.py"),
    ]
    subprocess.check_call(command, cwd=ROOT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
