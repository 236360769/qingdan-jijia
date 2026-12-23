"""Pure-Python, read-only parser for the observed GSP model version 21.

This module does not open DLLs, evaluate expressions, contact services, or mutate
source files. Complete coverage is reported only after every table is consumed.
"""
import base64
import math
import re
import struct
import zlib

from schema_reader import SchemaError, read_db_schema, read_model_info


class GSPError(ValueError):
    pass


MASK_MODEL = struct.pack("<8I", 0xccdebfc5, 0xbb69ee8f, 0x9fdb7eff,
                         0xb1c2376b, 0x7f1ebb25, 0xf5c27796,
                         0xffcdfb83, 0x0efcba52)
MASK_DATA = bytes.fromhex("f5b4ccfc6dbb60ac0f6ed10e5a29a1b2"
                          "12bb0c8f6638c2f538bfabff0259cc9e")
DATA_SIGNATURE = (b"\x06_DATA_\x02\x00\x00\x00\x02\x03\x00\x00\x00"
                  b"\x01\x00\x01\x04\x08\x00\x00\x00")
STREAM_PREFIX = bytes.fromhex("ffffffff0c050200a8030000")
STREAM_NAME = "_DATA_STREAM_".encode("utf-16le")
BASE64 = re.compile(rb"[A-Za-z0-9+/]+={0,2}")


class _Budget:
    def __init__(self, decoded, records):
        self.max_decoded = decoded
        self.max_records = records
        self.decoded = 0
        self.records = 0
        self.values = 0
        self.max_values = min(20000000, max(10000, records * 4096))
        self.non_finite = 0
        self.noncanonical_booleans = 0

    def reserve_records(self, count, fields):
        if count > self.max_records - self.records:
            raise GSPError("Record count budget exceeded (including nested tables)")
        if count * fields > self.max_values - self.values:
            raise GSPError("Decoded field-value count budget exceeded")
        self.records += count
        self.values += count * fields


def _u32(data, offset, end=None):
    end = len(data) if end is None else end
    if offset < 0 or end > len(data) or offset + 4 > end:
        raise GSPError("Truncated GSP integer")
    return struct.unpack_from("<I", data, offset)[0]


def _inflate(data, budget, *, exact=True):
    remaining = budget.max_decoded - budget.decoded
    if remaining <= 0:
        raise GSPError("Decompression byte budget exhausted")
    inflater = zlib.decompressobj()
    try:
        output = inflater.decompress(data, remaining + 1)
    except zlib.error as exc:
        raise GSPError("Invalid zlib stream") from exc
    if len(output) > remaining or inflater.unconsumed_tail:
        raise GSPError("Decompression byte budget exceeded")
    if not inflater.eof or (exact and inflater.unused_data):
        raise GSPError("Compressed stream does not exactly consume its declared extent")
    budget.decoded += len(output)
    return output, len(data) - len(inflater.unused_data)


def _decode_envelope(data, extra, mask, budget, *, exact=False):
    start = 96 + extra
    if len(data) <= start:
        raise GSPError("Truncated encoded GSP envelope")
    match = BASE64.match(data, start)
    if match is None:
        raise GSPError("Encoded GSP envelope has no base64 payload")
    used = match.end()
    if exact and used != len(data):
        raise GSPError("Encoded envelope has trailing bytes")
    try:
        ciphertext = base64.b64decode(match.group(), validate=True)
    except ValueError as exc:
        raise GSPError("Invalid envelope base64") from exc
    if not ciphertext or len(ciphertext) % 32:
        raise GSPError("Encoded payload is not aligned to 32-byte Rijndael blocks")
    try:
        from vendor.py3rijndael import Rijndael
    except ImportError as exc:
        raise GSPError("Missing bundled vendor.py3rijndael dependency") from exc
    key = bytes(value ^ (mask[i] if i % 2 == 0 else 0)
                for i, value in enumerate(data[:32]))
    previous = bytes(value ^ (mask[i] if i % 3 == 0 else 0)
                     for i, value in enumerate(data[64:96]))
    cipher = Rijndael(key, block_size=32)
    plain = bytearray()
    for offset in range(0, len(ciphertext), 32):
        block = ciphertext[offset:offset + 32]
        plain.extend(a ^ b for a, b in zip(block, cipher.encrypt(previous)))
        previous = block
    padding = plain[-1]
    if not 1 <= padding <= 32 or plain[-padding:] != bytes([padding]) * padding:
        raise GSPError("Encoded GSP payload has invalid padding")
    output, _ = _inflate(bytes(plain[:-padding]), budget)
    return output, used


def _decoded_payload(payload, budget):
    if len(payload) >= 2 and payload[0] == 0x78 and (payload[0] * 256 + payload[1]) % 31 == 0:
        return _inflate(payload, budget)[0]
    return _decode_envelope(payload, 0, MASK_DATA, budget, exact=True)[0]


def _blocks(data, max_tables=10000):
    result = []
    cursor = 0
    while True:
        found = data.find(DATA_SIGNATURE, cursor)
        if found < 0:
            break
        offset = found + 1
        if offset + 44 > len(data):
            raise GSPError("Truncated DATA block header")
        size = _u32(data, offset + 32)
        end = offset + 36 + size
        if size < 8 or end >= len(data) or data[end] != 255:
            raise GSPError("DATA block extent or terminator is invalid")
        if len(result) >= max_tables:
            raise GSPError("DATA block count budget exceeded")
        result.append({"ordinal": len(result), "offset": offset,
                       "payload_start": offset + 44, "end": end})
        cursor = end + 1
    return result


class _RecordReader:
    def __init__(self, data, budget, *, max_depth=16):
        self.data = data
        self.pos = 0
        self.budget = budget
        self.max_depth = max_depth

    def read(self, count):
        if count < 0 or self.pos + count > len(self.data):
            raise GSPError("Value exceeds the DATA stream extent")
        value = self.data[self.pos:self.pos + count]
        self.pos += count
        return value

    def u32(self):
        return struct.unpack("<I", self.read(4))[0]

    def string(self):
        count = self.u32()
        if count > 1000000:
            raise GSPError("String character budget exceeded")
        try:
            return self.read(count * 2).decode("utf-16le")
        except UnicodeError as exc:
            raise GSPError("Invalid UTF-16 DATA string") from exc

    def rows(self, fields, depth=0, expected=None):
        if depth > self.max_depth:
            raise GSPError("Nested record depth budget exceeded")
        if self.read(12) != STREAM_PREFIX:
            raise GSPError("Unsupported DATA stream signature")
        count = self.u32()
        if self.read(4) != struct.pack("<I", 13) or self.read(26) != STREAM_NAME or self.read(1) != b"\x01":
            raise GSPError("Unsupported DATA stream name or flags")
        if expected is not None and count != expected:
            raise GSPError("DATA record count differs from model information")
        self.budget.reserve_records(count, len(fields))
        result = []
        for row_number in range(count):
            row = {}
            for field in fields:
                try:
                    row[field["name"]] = self.value(field, depth)
                except GSPError as exc:
                    raise GSPError(f"Row {row_number}, field {field['name']}, byte {self.pos}: {exc}") from exc
            result.append(row)
        return result

    def value(self, field, depth):
        marker = self.read(1)[0]
        if marker == 9 or (marker == 1 and field["kind"] == 4):
            value = None
        else:
            if marker not in (0, 3, 8):
                raise GSPError(f"Unsupported value marker {marker}")
            dtype = field["data_type"] & 255
            if dtype in (0, 10):
                value = self.string()
            elif dtype == 1:
                boolean = self.read(1)[0]
                if boolean in (0, 1):
                    value = bool(boolean)
                else:
                    self.budget.noncanonical_booleans += 1
                    value = {"boolean": bool(boolean), "raw_u8": boolean}
            elif dtype == 2:
                value = struct.unpack("<i", self.read(4))[0]
            elif dtype in (7, 8, 9):
                raw = self.read(8)
                value = struct.unpack("<d", raw)[0]
                if not math.isfinite(value):
                    self.budget.non_finite += 1
                    value = {"non_finite": "NaN" if math.isnan(value) else ("Infinity" if value > 0 else "-Infinity"),
                             "ieee754_le_hex": raw.hex()}
            elif dtype == 11:
                size = self.u32()
                if size > min(32000000, self.budget.max_decoded):
                    raise GSPError("Blob byte budget exceeded")
                value = {"blob": self.read(size).hex()}
            elif dtype == 12:
                if "nested_fields" not in field:
                    raise GSPError("Nested table has no decoded schema")
                value = {"rows": self.rows(field["nested_fields"], depth + 1)}
            else:
                raise GSPError(f"Unsupported field data type {dtype}")
        if field["kind"] == 4:
            return {"value": value, "expression": self.string()}
        return value


def parse_gsp(data: bytes, max_decoded=256 * 1024 * 1024, max_records=1000000):
    """Return parsed tables with explicit coverage/errors for a GSP byte string."""
    if not isinstance(data, bytes):
        raise TypeError("data must be bytes")
    if max_decoded <= 0 or max_records <= 0:
        raise ValueError("Parser budgets must be positive")
    budget = _Budget(max_decoded, max_records)
    result = {"tables": [], "coverage": {"status": "failed", "model_version": None,
              "expected_tables": None, "parsed_tables": 0, "failed_tables": 0,
              "unmapped_blocks": None, "decoded_bytes": 0, "records": 0,
              "non_finite_values": 0, "noncanonical_booleans": 0}, "errors": []}
    stage = "header"
    try:
        if data[:14] != b"\x0dGSPModel File":
            raise GSPError("Unsupported GSP file signature")
        version = _u32(data, 14)
        result["coverage"]["model_version"] = version
        extra = {19: 15, 20: 16, 21: 17}.get(version)
        if extra is None:
            result["coverage"]["status"] = "unsupported"
            raise GSPError(
                f"Unsupported GSP model version {version}; versions 19, 20 and 21 are validated"
            )
        if len(data) < 148 or _u32(data, 18) != len(data):
            raise GSPError("GSP declared file length does not match member bytes")
        stage = "model_info"
        model, first_used = _decode_envelope(data[34:], extra, MASK_MODEL, budget)
        databases = read_model_info(model)
        base = 34 + first_used
        result["coverage"]["expected_tables"] = sum(len(d["tables"]) for d in databases)
        stage = "schemas"
        schemas = {}
        schema_ranges = []
        for database in databases:
            metadata = database["raw_metadata"]
            start, end = base + metadata[2], base + metadata[1]
            if not 0 <= start < start + 8 < end <= len(data):
                raise GSPError("Database schema extent is invalid")
            if any(start < prior_end and prior_start < end for prior_start, prior_end in schema_ranges):
                raise GSPError("Database schema extents overlap")
            schema_ranges.append((start, end))
            decoded = _decoded_payload(data[start + 8:end], budget)
            schema = read_db_schema(decoded)
            if len(schema) != len(database["tables"]):
                raise GSPError("Schema/model table counts differ")
            schemas[database["name"]] = schema
        stage = "data_inventory"
        blocks = _blocks(data)
        by_offset = {block["offset"]: block for block in blocks}
        if len(by_offset) != len(blocks) or len(blocks) != result["coverage"]["expected_tables"]:
            raise GSPError("DATA block inventory differs from model table count")
        selected = set()
        plans = []
        for database in databases:
            for info in database["tables"]:
                schema = schemas[database["name"]][info["ordinal"]]
                if (schema["name"], schema["namespace"]) != (info["name"], info["namespace"]):
                    raise GSPError("Schema/model table identity differs")
                name_units = len(info["qualified_name"].encode("utf-16le")) // 2
                offset = info["data_virtual_offset"] + base + 1 - name_units
                block = by_offset.get(offset)
                if block is None or offset in selected:
                    raise GSPError("Model DATA location does not identify one physical block")
                if info["record_count"] > max_records:
                    raise GSPError("Model table record count budget exceeded")
                selected.add(offset)
                plans.append((database["name"], info, schema, block))
        result["coverage"]["unmapped_blocks"] = len(blocks) - len(selected)
        if len(selected) != len(blocks):
            raise GSPError("Unmapped DATA blocks remain")
        stage = "records"
        for db_name, info, schema, block in plans:
            try:
                decoded = _decoded_payload(data[block["payload_start"]:block["end"]], budget)
                reader = _RecordReader(decoded, budget)
                rows = reader.rows(schema["fields"], expected=info["record_count"])
                if reader.pos != len(decoded):
                    raise GSPError("Table records leave trailing decoded bytes")
                result["tables"].append({"database": db_name, "namespace": schema["namespace"],
                    "name": schema["name"], "source_block": block["ordinal"],
                    "source_offset": block["offset"], "schema": schema["fields"], "rows": rows})
            except (GSPError, SchemaError, UnicodeError, struct.error) as exc:
                result["errors"].append({"stage": "records", "database": db_name,
                    "table": info["qualified_name"], "source_block": block["ordinal"],
                    "source_offset": block["offset"], "record_count": info["record_count"],
                    "error": str(exc)})
        result["coverage"]["status"] = "partial" if result["errors"] else "complete"
    except (GSPError, SchemaError, UnicodeError, struct.error, OverflowError) as exc:
        result["errors"].append({"stage": stage, "error": str(exc)})
    result["coverage"].update({"parsed_tables": len(result["tables"]),
        "failed_tables": sum(e["stage"] == "records" for e in result["errors"]),
        "decoded_bytes": budget.decoded, "records": budget.records,
        "non_finite_values": budget.non_finite,
        "noncanonical_booleans": budget.noncanonical_booleans})
    return result
