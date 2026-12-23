"""Strict inventory of the observed GSP DATA framing; no business schema inference."""
from __future__ import annotations
from dataclasses import dataclass
import struct
import zlib


MARKER = b'\x06_DATA_\x02\x00\x00\x00\x02\x03\x00\x00\x00\x01\x00\x01\x04\x08\x00\x00\x00'


@dataclass
class DataBlock:
    ordinal: int
    offset: int
    stored_length: int
    status: str
    record_count: int | None
    decoded: bytes | None


def iter_data_blocks(data: bytes, max_decoded: int = 32 * 1024 * 1024,
                     max_total_decoded: int = 256 * 1024 * 1024,
                     max_blocks: int = 10000):
    cursor = ordinal = total_decoded = 0
    while (at := data.find(MARKER, cursor)) >= 0:
        if ordinal >= max_blocks:
            raise ValueError('DATA block count limit')
        p = at + 1
        if p + 44 > len(data):
            raise ValueError('truncated DATA header')
        length = struct.unpack_from('<I', data, p + 32)[0]
        end = p + 36 + length
        if length < 8 or end > len(data):
            raise ValueError('DATA extent outside member')
        payload = data[p + 44:end]
        status, decoded, count = 'encoded-or-unknown', None, None
        if payload[:2] in (b'\x78\x9c', b'\x78\xda', b'\x78\x01'):
            limit = min(max_decoded, max_total_decoded - total_decoded)
            if limit < 0:
                raise ValueError('DATA total decompression limit')
            dec = zlib.decompressobj()
            decoded = dec.decompress(payload, limit + 1)
            if len(decoded) > limit or dec.unconsumed_tail:
                raise ValueError('DATA decompression limit')
            if not dec.eof or dec.unused_data:
                raise ValueError('DATA compressed extent mismatch')
            if len(decoded) < 47 or decoded[20:46] != '_DATA_STREAM_'.encode('utf-16le'):
                raise ValueError('unrecognized decompressed stream')
            count = struct.unpack_from('<I', decoded, 12)[0]
            status = 'zlib-data-stream'
            total_decoded += len(decoded)
        yield DataBlock(ordinal, p, length, status, count, decoded)
        cursor, ordinal = end, ordinal + 1
