# -*- coding: utf-8 -*-
"""Prepare the desktop pricing engine for the current machine or a target Mac architecture."""
from __future__ import annotations

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINE_OUT = ROOT / "dist-engine" / "qingdan-engine"
PYTHON_RELEASE = "20261215"
PYTHON_VERSION = "3.12.16"
PYTHON_ASSETS = {
    "arm64": {
        "triple": "aarch64-apple-darwin",
        "sha256": "8f49cf65aeaf5f9e412ba809c8fd298bdd062e51995dcbe68fc566d70495ead4",
    },
}


def host_arch() -> str:
    machine = platform.machine().lower()
    if machine in ("arm64", "aarch64"):
        return "arm64"
    if machine in ("x86_64", "amd64"):
        return "x64"
    return machine


def target_arch() -> str:
    requested = (os.environ.get("QINGDAN_TARGET_ARCH") or "").strip().lower()
    return requested or host_arch()


def freeze_native() -> None:
    subprocess.check_call([sys.executable, str(ROOT / "scripts" / "build_engine.py")], cwd=ROOT)


def download(url: str, dest: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "qingdan-jijia"})
    with urllib.request.urlopen(request, timeout=120) as response, dest.open("wb") as handle:
        shutil.copyfileobj(response, handle)


def bundle_python(arch: str) -> None:
    asset = PYTHON_ASSETS.get(arch)
    if not asset:
        raise SystemExit(f"没有适用于 {arch} 的独立 Python")
    filename = f"cpython-{PYTHON_VERSION}+{PYTHON_RELEASE}-{asset['triple']}-install_only.tar.gz"
    url = f"https://github.com/astral-sh/python-build-standalone/releases/download/{PYTHON_RELEASE}/{filename}"
    if ENGINE_OUT.exists():
        shutil.rmtree(ENGINE_OUT)
    ENGINE_OUT.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / filename
        download(url, archive)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        if digest != asset["sha256"]:
            raise SystemExit("独立 Python 校验失败")
        with tarfile.open(archive, "r:gz") as tar:
            tar.extractall(ENGINE_OUT, filter="data")
    python = ENGINE_OUT / "python" / "bin" / "python3"
    if not python.exists():
        raise SystemExit("独立 Python 没有解开")
    source = ENGINE_OUT / "src"
    shutil.copytree(ROOT / "engine", source, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "test_engine.py"))
    # The Intel runner cannot execute this arm64 interpreter, so install wheels for the target platform.
    subprocess.check_call([
        sys.executable, "-m", "pip", "install",
        "--upgrade",
        "--platform", "macosx_11_0_arm64",
        "--python-version", "3.12",
        "--implementation", "cp",
        "--abi", "cp312",
        "--only-binary=:all:",
        "--target", str(ENGINE_OUT / "python" / "lib" / "python3.12" / "site-packages"),
        "openpyxl==3.1.5",
    ])


def main() -> int:
    target = target_arch()
    if sys.platform == "darwin" and target != host_arch():
        bundle_python(target)
        return 0
    freeze_native()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
