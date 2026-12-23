# -*- coding: utf-8 -*-
"""Read a Glodon .GBQ7 container and parse its core native GSP tables."""
from __future__ import annotations

import configparser
import hashlib
import io
import re
import sys
import zipfile
from pathlib import Path

PARSER_DIR = Path(__file__).resolve().parent / "vendor" / "parser"
if str(PARSER_DIR) not in sys.path:
    sys.path.insert(0, str(PARSER_DIR))

from gsp_reader import parse_gsp  # noqa: E402

CORE_RE = re.compile(r"^(?:(ssFiles/\d+)/)?GSPFiles/(Bid|GBQ_\d+)\.GSP$", re.I)


class NativeReadError(ValueError):
    pass


def _read_overview(z, names):
    for candidate in ("Overview.ini",):
        if candidate in names:
            data = z.read(candidate)
            encodings = ("utf-16",) if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "gb18030")
            for enc in encodings:
                try:
                    text = data.decode(enc)
                    break
                except UnicodeError:
                    continue
            else:
                continue
            ini = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                ini.read_file(io.StringIO(text))
            except configparser.Error:
                continue
            if ini.has_section("General"):
                return {k: ini.get("General", k) for k in (
                    "Version", "SP", "Region", "Description", "ProjectAmount", "GBQFileType")}
    return {}


def read_gbq7(path, scope="root", cache_json=None):
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise NativeReadError("输入文件不存在: %s" % path)
    if not zipfile.is_zipfile(path):
        raise NativeReadError("不是有效的 GBQ6/GBQ7（ZIP 容器）文件: %s" % path)

    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    size = path.stat().st_size
    parsed = {}
    errors = []
    members = []
    with zipfile.ZipFile(path, "r") as z:
        names = set(z.namelist())
        overview = _read_overview(z, names)
        for zi in z.infolist():
            if zi.is_dir():
                continue
            m = CORE_RE.fullmatch(zi.filename)
            is_core = bool(m and (m.group(1) or "root") == scope)
            members.append({
                "member": zi.filename,
                "bytes": zi.file_size,
                "compressed_bytes": zi.compress_size,
                "kind": "GSPModel" if zi.filename.lower().endswith(".gsp") else Path(zi.filename).suffix.lstrip(".") or "file",
                "is_core": is_core,
                "encrypted": bool(zi.flag_bits & 1),
            })
            if not is_core:
                continue
            try:
                raw = z.read(zi)
                native = parse_gsp(raw)
                parsed[zi.filename] = native
                for err in native.get("errors", []):
                    errors.append({"member": zi.filename, "error": err})
            except Exception as exc:  # noqa: BLE001
                errors.append({"member": zi.filename, "error": str(exc)})

    if not parsed:
        raise NativeReadError("未找到可解析的核心 GSP 成员（GSPFiles/Bid.GSP、GSPFiles/GBQ_n.GSP）")

    if cache_json:
        import json
        cp = Path(cache_json)
        cp.parent.mkdir(parents=True, exist_ok=True)
        cp.write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")

    return {
        "parsed": parsed,
        "metadata": overview,
        "container_members": members,
        "errors": errors,
        "sha256": digest,
        "size": size,
        "scope": scope,
        "path": str(path),
        "name": path.name,
    }
