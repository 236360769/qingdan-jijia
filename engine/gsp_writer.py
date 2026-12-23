# -*- coding: utf-8 -*-
"""Write GSPModel v21 files that the bundled read-only parser can reopen.

The writer rebuilds model information, database schemas and DATA streams from
parsed tables. Payloads use zlib, which the reader accepts alongside the
Rijndael envelope used by some Glodon files.
"""
from __future__ import annotations

import base64
import os
import struct
import sys
import zlib
from pathlib import Path

PARSER_DIR = Path(__file__).resolve().parent / "vendor" / "parser"
if str(PARSER_DIR) not in sys.path:
    sys.path.insert(0, str(PARSER_DIR))

from gsp_reader import (  # noqa: E402
    DATA_SIGNATURE,
    MASK_MODEL,
    STREAM_NAME,
    STREAM_PREFIX,
    parse_gsp,
)
from vendor.py3rijndael import Rijndael  # noqa: E402


class GSPWriteError(ValueError):
    pass


def _u32(n: int) -> bytes:
    return struct.pack("<I", int(n) & 0xFFFFFFFF)


def _qstr(text: str) -> bytes:
    raw = (text or "").encode("utf-16le")
    return _u32(len(raw) // 2) + raw


def _chunk(tag: int, payload: bytes) -> bytes:
    return bytes([tag]) + _u32(len(payload)) + payload


def _object(label: bytes, version: int, body: bytes) -> bytes:
    return bytes([len(label)]) + label + _u32(version) + body + b"\xff"


def encode_field(field: dict) -> bytes:
    kind = int(field.get("kind") or 0)
    attrs = [field.get("name") or ""]
    base_attrs = list(field.get("base_attributes") or ["", "", "", "", ""])
    while len(base_attrs) < 5:
        base_attrs.append("")
    attrs.extend(base_attrs[:5])
    base = b"".join(_qstr(a) for a in attrs)
    base += bytes([int(field.get("type_flag") or 0)])
    base += _u32(int(field.get("data_type") or 0))
    body = _chunk(2, base)
    if kind == 7:
        nested = {
            "name": (field.get("nested_table") or {}).get("name") or field["name"],
            "namespace": (field.get("nested_table") or {}).get("namespace") or "",
            "fields": field.get("nested_fields") or [],
        }
        body += _chunk(11, encode_table_object(nested))
    return bytes([kind]) + body + b"\xff"


def encode_table_object(table: dict) -> bytes:
    base = _qstr(table.get("namespace") or "") + _qstr(table.get("name") or "")
    fields = table.get("fields") or []
    field_list = _u32(len(fields)) + b"".join(encode_field(f) for f in fields)
    collection = _chunk(1, field_list) + b"\xff"
    body = _chunk(2, base) + _chunk(4, collection)
    return _object(b"_TABLE_SCHEMA_", 1, body)


def encode_db_schema(tables: list[dict]) -> bytes:
    parts = [_u32(len(tables))]
    for table in tables:
        parts.append(bytes([int(table.get("kind") or 0)]))
        parts.append(encode_table_object(table))
    return _object(b"_DB_SCHEMA_", 1, _chunk(1, b"".join(parts)))


def encode_model_info(databases: list[dict]) -> bytes:
    db_parts = [_u32(len(databases))]
    for db in databases:
        name = db["name"]
        meta = db.get("raw_metadata") or [0, 0, 0, 0]
        name_payload = _qstr(name) + struct.pack("<4I", *[int(x) for x in meta])
        tables = db["tables"]
        table_blob = _u32(len(tables))
        for table in tables:
            qualified = table.get("qualified_name") or (
                ("%s:%s" % (table["namespace"], table["name"])) if table.get("namespace") else table["name"]
            )
            integers = table.get("raw_metadata") or [0, 0, table.get("record_count") or 0,
                                                     table.get("data_virtual_offset") or 0, 0, 0]
            integers = list(integers) + [0] * 6
            ordinal = _chunk(3, _u32(table.get("ordinal") or 0))
            ident = _chunk(2, _qstr(qualified) + struct.pack("<6I", *[int(x) for x in integers[:6]]))
            table_blob += ordinal + ident + b"\xff"
        db_body = _chunk(2, name_payload) + _chunk(1, table_blob)
        db_parts.append(db_body + b"\xff")
    return _object(b"_Model_SCHEMA_", 2, _chunk(1, b"".join(db_parts)))


def _encode_string(value) -> bytes:
    text = "" if value is None else str(value)
    raw = text.encode("utf-16le")
    return _u32(len(raw) // 2) + raw


def encode_value(field: dict, value) -> bytes:
    kind = int(field.get("kind") or 0)
    expression = ""
    raw = value
    if kind == 4:
        if isinstance(value, dict) and "expression" in value:
            raw = value.get("value")
            expression = value.get("expression") or ""
        elif value is None:
            raw = None
        out = bytearray()
        if raw is None:
            out.append(1)
        else:
            out.append(0)
            out.extend(_encode_plain(field, raw))
        out.extend(_encode_string(expression))
        return bytes(out)
    if raw is None:
        return b"\x09"
    return b"\x00" + _encode_plain(field, raw)


def _encode_plain(field: dict, value) -> bytes:
    dtype = int(field.get("data_type") or 0) & 255
    if dtype in (0, 10):
        return _encode_string(value)
    if dtype == 1:
        if isinstance(value, dict) and "raw_u8" in value:
            return bytes([int(value["raw_u8"]) & 255])
        return b"\x01" if value else b"\x00"
    if dtype == 2:
        return struct.pack("<i", int(value or 0))
    if dtype in (7, 8, 9):
        if isinstance(value, dict) and value.get("ieee754_le_hex"):
            return bytes.fromhex(value["ieee754_le_hex"])
        return struct.pack("<d", float(value or 0))
    if dtype == 11:
        blob = b""
        if isinstance(value, dict) and value.get("blob"):
            blob = bytes.fromhex(value["blob"])
        elif isinstance(value, (bytes, bytearray)):
            blob = bytes(value)
        return _u32(len(blob)) + blob
    if dtype == 12:
        rows = []
        if isinstance(value, dict):
            rows = value.get("rows") or []
        return encode_rows(field.get("nested_fields") or [], rows)
    raise GSPWriteError("不支持的字段类型 %s (%s)" % (field.get("name"), dtype))


def encode_rows(fields: list[dict], rows: list[dict]) -> bytes:
    out = bytearray(STREAM_PREFIX)
    out += _u32(len(rows))
    out += _u32(13)
    out += STREAM_NAME
    out += b"\x01"
    for row in rows:
        for field in fields:
            out += encode_value(field, row.get(field["name"]))
    return bytes(out)


def encode_envelope(plain: bytes, extra: int, mask: bytes) -> bytes:
    compressed = zlib.compress(plain, 9)
    pad = 32 - (len(compressed) % 32)
    if pad == 0:
        pad = 32
    padded = compressed + bytes([pad]) * pad
    stored_key = os.urandom(32)
    stored_iv = os.urandom(32)
    key = bytes(value ^ (mask[i] if i % 2 == 0 else 0) for i, value in enumerate(stored_key))
    previous = bytes(value ^ (mask[i] if i % 3 == 0 else 0) for i, value in enumerate(stored_iv))
    cipher = Rijndael(key, block_size=32)
    ciphertext = bytearray()
    for offset in range(0, len(padded), 32):
        block = padded[offset:offset + 32]
        keystream = cipher.encrypt(previous)
        enc = bytes(a ^ b for a, b in zip(block, keystream))
        ciphertext.extend(enc)
        previous = enc
    header = stored_key + os.urandom(32) + stored_iv + os.urandom(extra)
    if len(header) != 96 + extra:
        raise GSPWriteError("envelope header length mismatch")
    return header + base64.b64encode(bytes(ciphertext))


def encode_data_block(stream: bytes) -> bytes:
    payload = zlib.compress(stream, 9)
    size = len(payload) + 8
    # DATA_SIGNATURE is 27 bytes and starts one byte before the block offset.
    # Signature is 24 bytes and starts one byte before the block offset.
    # payload_start = offset + 44 = found + 45, size sits at found + 33.
    header = bytearray(DATA_SIGNATURE + b"\x00" * 21)
    struct.pack_into("<I", header, 33, size)
    return bytes(header) + payload + b"\xff"


def _schema_tables_from_parsed(parsed: dict) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for table in parsed.get("tables") or []:
        grouped.setdefault(table["database"], []).append({
            "name": table["name"],
            "namespace": table.get("namespace") or "",
            "kind": 0,
            "fields": table.get("schema") or [],
            "rows": table.get("rows") or [],
        })
    return grouped


def _model_version(parsed: dict) -> int:
    version = int((parsed.get("coverage") or {}).get("model_version") or 21)
    if version not in (19, 20, 21):
        raise GSPWriteError("不支持写回 GSP 版本 %s" % version)
    return version


def _model_extra(version: int) -> int:
    return {19: 15, 20: 16, 21: 17}[version]


def write_gsp(parsed: dict) -> bytes:
    """Rebuild a GSP member from a parse_gsp() result."""
    if parsed.get("errors") and parsed.get("coverage", {}).get("status") not in ("complete", "partial"):
        raise GSPWriteError("源 GSP 解析失败，无法写回")
    grouped = _schema_tables_from_parsed(parsed)
    if not grouped:
        raise GSPWriteError("没有可写回的数据表")

    # Placeholder model so we can measure the envelope, then patch offsets.
    databases_meta = []
    schema_blobs = []
    data_blobs = []
    for db_name, tables in grouped.items():
        schema_blobs.append(b"\x00" * 8 + zlib.compress(encode_db_schema(tables), 9))
        for ordinal, table in enumerate(tables):
            stream = encode_rows(table["fields"], table["rows"])
            data_blobs.append((db_name, ordinal, table, encode_data_block(stream)))

    def build(base_guess: int) -> tuple[bytes, int]:
        cursor_schema_meta = []
        # We'll assemble after knowing base. First encode model with dummy offsets,
        # measure envelope length, then rebuild.
        return b"", 0

    # Two-pass: encode model with temporary metadata, measure base, then rewrite.
    dummy_dbs = []
    for db_name, tables in grouped.items():
        dummy_tables = []
        for ordinal, table in enumerate(tables):
            qualified = ("%s:%s" % (table["namespace"], table["name"])) if table["namespace"] else table["name"]
            dummy_tables.append({
                "ordinal": ordinal,
                "name": table["name"],
                "namespace": table["namespace"],
                "qualified_name": qualified,
                "record_count": len(table["rows"]),
                "data_virtual_offset": ordinal + 1,
                "raw_metadata": [0, 0, len(table["rows"]), ordinal + 1, 0, 0],
            })
        dummy_dbs.append({"name": db_name, "raw_metadata": [0, 0, 0, 0], "tables": dummy_tables})

    version = _model_version(parsed)
    extra = _model_extra(version)
    model_plain = encode_model_info(dummy_dbs)
    envelope = encode_envelope(model_plain, extra, MASK_MODEL)
    base = 34 + len(envelope)

    # Layout schemas then data blocks.
    body = bytearray()
    schema_ranges = []
    cursor = base
    for blob in schema_blobs:
        start = cursor
        body += blob
        cursor += len(blob)
        schema_ranges.append((start, cursor))

    data_offsets = []
    for _db, _ord, table, blob in data_blobs:
        # block offset is the position of "_DATA_", one byte after signature start
        found = len(bytes(body)) + base  # absolute position of signature? body starts at base
        # We'll append and record absolute found.
        abs_found = base + len(body)
        body += blob
        data_offsets.append(abs_found + 1)

    final_dbs = []
    data_index = 0
    for db_i, (db_name, tables) in enumerate(grouped.items()):
        start, end = schema_ranges[db_i]
        meta = [0, end - base, start - base, 0]
        out_tables = []
        for ordinal, table in enumerate(tables):
            qualified = ("%s:%s" % (table["namespace"], table["name"])) if table["namespace"] else table["name"]
            name_units = len(qualified.encode("utf-16le")) // 2
            offset = data_offsets[data_index]
            data_index += 1
            virtual = offset - base - 1 + name_units
            out_tables.append({
                "ordinal": ordinal,
                "name": table["name"],
                "namespace": table["namespace"],
                "qualified_name": qualified,
                "record_count": len(table["rows"]),
                "data_virtual_offset": virtual,
                "raw_metadata": [0, 0, len(table["rows"]), virtual, 0, 0],
            })
        final_dbs.append({"name": db_name, "raw_metadata": meta, "tables": out_tables})

    model_plain = encode_model_info(final_dbs)
    envelope = encode_envelope(model_plain, extra, MASK_MODEL)
    new_base = 34 + len(envelope)
    if new_base != base:
        # Offset integers are fixed width, but zlib size can still change.
        # Rebuild schema/data placement against the new base.
        base = new_base
        body = bytearray()
        schema_ranges = []
        cursor = base
        for blob in schema_blobs:
            start = cursor
            body += blob
            cursor += len(blob)
            schema_ranges.append((start, cursor))
        data_offsets = []
        for _db, _ord, table, blob in data_blobs:
            abs_found = base + len(body)
            body += blob
            data_offsets.append(abs_found + 1)
        final_dbs = []
        data_index = 0
        for db_i, (db_name, tables) in enumerate(grouped.items()):
            start, end = schema_ranges[db_i]
            meta = [0, end - base, start - base, 0]
            out_tables = []
            for ordinal, table in enumerate(tables):
                qualified = ("%s:%s" % (table["namespace"], table["name"])) if table["namespace"] else table["name"]
                name_units = len(qualified.encode("utf-16le")) // 2
                offset = data_offsets[data_index]
                data_index += 1
                virtual = offset - base - 1 + name_units
                out_tables.append({
                    "ordinal": ordinal,
                    "name": table["name"],
                    "namespace": table["namespace"],
                    "qualified_name": qualified,
                    "record_count": len(table["rows"]),
                    "data_virtual_offset": virtual,
                    "raw_metadata": [0, 0, len(table["rows"]), virtual, 0, 0],
                })
            final_dbs.append({"name": db_name, "raw_metadata": meta, "tables": out_tables})
        model_plain = encode_model_info(final_dbs)
        envelope = encode_envelope(model_plain, extra, MASK_MODEL)
        if 34 + len(envelope) != base:
            raise GSPWriteError("模型信息长度在回写偏移后仍不稳定")

    header = bytearray(b"\x0dGSPModel File")
    header += _u32(version)
    total = 34 + len(envelope) + len(body)
    header += _u32(total)
    header += b"\x00" * (34 - len(header))
    blob = bytes(header) + envelope + bytes(body)
    if len(blob) != total:
        raise GSPWriteError("GSP 长度与文件头不一致")
    check = parse_gsp(blob)
    if check.get("coverage", {}).get("status") != "complete":
        raise GSPWriteError("写回后的 GSP 无法完整解析: %s" % check.get("errors"))
    return blob


def rewrite_member(original: bytes, parsed: dict) -> bytes:
    """Write parsed tables back. original is unused except as a format hint."""
    del original
    return write_gsp(parsed)
