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

from runtime_paths import parser_dir

PARSER_DIR = parser_dir()
if str(PARSER_DIR) not in sys.path:
    sys.path.insert(0, str(PARSER_DIR))

from gsp_reader import parse_gsp  # noqa: E402

CORE_RE = re.compile(r"^(?:(ssFiles/\d+)/)?GSPFiles/(Bid|GBQ_\d+)\.GSP$", re.I)
MAX_ZIP_MEMBERS = 400
MAX_MEMBER_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 256 * 1024 * 1024


class NativeReadError(ValueError):
    pass


def _read_overview(z, names):
    for candidate in ("Overview.ini",):
        if candidate in names:
            data = read_member(z, z.getinfo(candidate))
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


def safe_member_name(name):
    text = str(name or "").replace("\\", "/")
    if not text or text.startswith("/") or text.startswith("//"):
        return False
    parts = [part for part in text.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        return False
    if ":" in parts[0]:
        return False
    return True


def inspect_zip(archive):
    members = []
    total = 0
    for info in archive.infolist():
        name = info.filename.rstrip("/")
        if name and not safe_member_name(name):
            raise NativeReadError("工程文件包含不安全的路径")
        if info.is_dir():
            continue
        members.append(info)
        if info.file_size < 0 or info.file_size > MAX_MEMBER_BYTES:
            raise NativeReadError("工程文件成员过大")
        total += info.file_size
        if total > MAX_TOTAL_BYTES:
            raise NativeReadError("工程文件解压后过大")
    if len(members) > MAX_ZIP_MEMBERS:
        raise NativeReadError("工程文件成员过多")
    return members


def read_member(archive, info):
    with archive.open(info) as handle:
        raw = handle.read(MAX_MEMBER_BYTES + 1)
    if len(raw) > MAX_MEMBER_BYTES:
        raise NativeReadError("工程文件成员过大")
    return raw


def read_gbq7(path, scope="root", cache_json=None):
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise NativeReadError("输入文件不存在")
    if not zipfile.is_zipfile(path):
        raise NativeReadError("不是有效的 GBQ6/GBQ7 文件")

    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    size = path.stat().st_size
    parsed = {}
    errors = []
    members = []
    with zipfile.ZipFile(path, "r") as z:
        checked = inspect_zip(z)
        names = set(z.namelist())
        overview = _read_overview(z, names)
        total_read = 0
        for zi in checked:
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
                raw = read_member(z, zi)
                total_read += len(raw)
                if total_read > MAX_TOTAL_BYTES:
                    raise NativeReadError("工程文件解压后过大")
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
