"""Bounded readers for the schema TLVs observed in GSP model version 21.

Only decoded bytes are accepted. Strings and expressions are inert data.
"""
from dataclasses import dataclass
import struct


class SchemaError(ValueError):
    pass


@dataclass(frozen=True)
class Chunk:
    tag: int
    start: int
    end: int


class _SchemaReader:
    def __init__(self, data, *, max_tables=10000, max_fields=100000,
                 max_chunks=500000, max_depth=16, max_string_chars=1000000):
        self.data = data
        self.max_tables = max_tables
        self.max_fields = max_fields
        self.max_chunks = max_chunks
        self.max_depth = max_depth
        self.max_string_chars = max_string_chars
        self.field_count = 0
        self.chunk_count = 0

    def u32(self, pos, end):
        if pos < 0 or end > len(self.data) or pos + 4 > end:
            raise SchemaError("Truncated schema integer")
        return struct.unpack_from("<I", self.data, pos)[0]

    def string(self, pos, end):
        count = self.u32(pos, end)
        pos += 4
        if count > self.max_string_chars or pos + count * 2 > end:
            raise SchemaError("Schema string exceeds its bounds or character budget")
        try:
            text = self.data[pos:pos + count * 2].decode("utf-16le")
        except UnicodeError as exc:
            raise SchemaError("Invalid UTF-16 schema string") from exc
        return text, pos + count * 2

    def chunks(self, pos, end):
        if not 0 <= pos <= end <= len(self.data):
            raise SchemaError("Invalid schema container bounds")
        items = []
        tags = set()
        while pos < end:
            tag = self.data[pos]
            pos += 1
            if tag == 255:
                return items, pos
            size = self.u32(pos, end)
            pos += 4
            if pos + size > end:
                raise SchemaError("Schema TLV exceeds its container")
            self.chunk_count += 1
            if self.chunk_count > self.max_chunks:
                raise SchemaError("Schema TLV count budget exceeded")
            if tag in tags:
                raise SchemaError(f"Duplicate schema TLV tag {tag}")
            tags.add(tag)
            items.append(Chunk(tag, pos, pos + size))
            pos += size
        raise SchemaError("Schema container has no FF terminator")

    @staticmethod
    def one(items, tag):
        matches = [item for item in items if item.tag == tag]
        if len(matches) != 1:
            raise SchemaError(f"Expected one schema TLV {tag}; found {len(matches)}")
        return matches[0]

    def object(self, pos, end, label, version=1):
        prefix = bytes([len(label)]) + label
        if self.data[pos:pos + len(prefix)] != prefix:
            raise SchemaError(f"Missing {label.decode('ascii')} schema object")
        pos += len(prefix)
        actual = self.u32(pos, end)
        if actual != version:
            raise SchemaError(f"Unsupported {label.decode('ascii')} version {actual}")
        return self.chunks(pos + 4, end)

    @staticmethod
    def describe(items):
        return [{"tag": x.tag, "offset": x.start, "length": x.end - x.start}
                for x in items]

    def field(self, pos, end, depth):
        if depth > self.max_depth or pos >= end:
            raise SchemaError("Schema nesting depth exceeded or field is truncated")
        kind = self.data[pos]
        if kind > 7:
            raise SchemaError(f"Unsupported field kind {kind}")
        items, pos = self.chunks(pos + 1, end)
        base = self.one(items, 2)
        cursor = base.start
        attributes = []
        for _ in range(6):
            text, cursor = self.string(cursor, base.end)
            attributes.append(text)
        if not attributes[0] or cursor + 5 > base.end:
            raise SchemaError("Missing field name or field type")
        field = {"name": attributes[0], "caption": attributes[2], "kind": kind,
                 "data_type": self.u32(cursor + 1, base.end),
                 "type_flag": self.data[cursor],
                 "base_attributes": attributes[1:], "schema_offset": base.start,
                 "chunks": self.describe(items)}
        self.field_count += 1
        if self.field_count > self.max_fields:
            raise SchemaError("Total schema field budget exceeded")
        if kind == 7:
            if field["data_type"] & 255 != 12:
                raise SchemaError("Nested-table field has an unexpected data type")
            nested = self.one(items, 11)
            table, stop = self.table_object(nested.start, nested.end, None, depth + 1)
            if stop != nested.end:
                raise SchemaError("Trailing bytes after nested table schema")
            field["nested_fields"] = table.pop("fields")
            field["nested_table"] = table
        return field, pos

    def table_object(self, pos, end, kind, depth=0):
        if depth > self.max_depth:
            raise SchemaError("Schema nesting depth budget exceeded")
        items, pos = self.object(pos, end, b"_TABLE_SCHEMA_")
        base = self.one(items, 2)
        namespace, cursor = self.string(base.start, base.end)
        name, cursor = self.string(cursor, base.end)
        if not name:
            raise SchemaError("Empty table name")
        outer = self.one(items, 4)
        collection, stop = self.chunks(outer.start, outer.end)
        if stop != outer.end:
            raise SchemaError("Trailing bytes in field collection")
        field_list = self.one(collection, 1)
        count = self.u32(field_list.start, field_list.end)
        if count > self.max_fields - self.field_count:
            raise SchemaError("Schema field count budget exceeded")
        cursor = field_list.start + 4
        fields = []
        names = set()
        for ordinal in range(count):
            item, cursor = self.field(cursor, field_list.end, depth)
            if item["name"] in names:
                raise SchemaError(f"Duplicate field name in table {namespace}:{name}")
            names.add(item["name"])
            item["ordinal"] = ordinal
            fields.append(item)
        if cursor != field_list.end:
            raise SchemaError("Field count does not consume its schema extent")
        return {"name": name, "namespace": namespace, "kind": kind,
                "fields": fields, "schema_offset": base.start,
                "chunks": self.describe(items)}, pos

    def database(self):
        items, stop = self.object(0, len(self.data), b"_DB_SCHEMA_")
        if stop != len(self.data):
            raise SchemaError("Trailing bytes after database schema")
        table_list = self.one(items, 1)
        count = self.u32(table_list.start, table_list.end)
        if count > self.max_tables:
            raise SchemaError("Schema table count budget exceeded")
        cursor = table_list.start + 4
        tables = []
        names = set()
        for ordinal in range(count):
            if cursor >= table_list.end:
                raise SchemaError("Truncated table kind")
            kind = self.data[cursor]
            table, cursor = self.table_object(cursor + 1, table_list.end, kind)
            identity = (table["namespace"], table["name"])
            if identity in names:
                raise SchemaError("Duplicate table identity in database schema")
            names.add(identity)
            table["ordinal"] = ordinal
            tables.append(table)
        if cursor != table_list.end:
            raise SchemaError("Table count does not consume its schema extent")
        return tables

    def model_info(self):
        items, stop = self.object(0, len(self.data), b"_Model_SCHEMA_", version=2)
        if stop != len(self.data):
            raise SchemaError("Trailing bytes after model information")
        db_list = self.one(items, 1)
        count = self.u32(db_list.start, db_list.end)
        if count > min(1000, self.max_tables):
            raise SchemaError("Model database count budget exceeded")
        cursor = db_list.start + 4
        databases = []
        db_names = set()
        table_total = 0
        all_offsets = set()
        for db_ordinal in range(count):
            db_items, cursor = self.chunks(cursor, db_list.end)
            base = self.one(db_items, 2)
            name, offset = self.string(base.start, base.end)
            if not name or name in db_names or base.end - offset != 16:
                raise SchemaError("Duplicate/empty database name or unsupported model database metadata")
            db_names.add(name)
            metadata = list(struct.unpack_from("<4I", self.data, offset))
            table_list = self.one(db_items, 1)
            size = self.u32(table_list.start, table_list.end)
            table_total += size
            if table_total > self.max_tables:
                raise SchemaError("Model table count budget exceeded")
            offset = table_list.start + 4
            tables = []
            ordinals = set()
            names = set()
            for _ in range(size):
                fields, offset = self.chunks(offset, table_list.end)
                ordinal_chunk = self.one(fields, 3)
                if ordinal_chunk.end - ordinal_chunk.start != 4:
                    raise SchemaError("Invalid model table ordinal extent")
                ordinal = self.u32(ordinal_chunk.start, ordinal_chunk.end)
                base = self.one(fields, 2)
                qualified, extra = self.string(base.start, base.end)
                if base.end - extra != 24 or not qualified:
                    raise SchemaError("Unsupported model table metadata")
                integers = list(struct.unpack_from("<6I", self.data, extra))
                namespace, separator, short_name = qualified.partition(":")
                if not separator:
                    short_name, namespace = namespace, ""
                if ordinal in ordinals or qualified in names or integers[3] in all_offsets:
                    raise SchemaError("Duplicate model table ordinal, name or data location")
                ordinals.add(ordinal)
                names.add(qualified)
                all_offsets.add(integers[3])
                tables.append({"ordinal": ordinal, "qualified_name": qualified,
                               "namespace": namespace, "name": short_name,
                               "raw_metadata": integers, "record_count": integers[2],
                               "data_virtual_offset": integers[3]})
            if offset != table_list.end or ordinals != set(range(size)):
                raise SchemaError("Model table ordinals/count do not match their extent")
            databases.append({"name": name, "ordinal": db_ordinal,
                              "raw_metadata": metadata, "tables": tables})
        if cursor != db_list.end:
            raise SchemaError("Model database count does not consume its extent")
        return databases


def read_db_schema(data, **limits):
    return _SchemaReader(data, **limits).database()


def read_model_info(data, **limits):
    return _SchemaReader(data, **limits).model_info()
