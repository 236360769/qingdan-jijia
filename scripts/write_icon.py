# -*- coding: utf-8 -*-
"""Write a simple app icon used by the desktop packages."""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

SIZE = 512
OUT = Path(__file__).resolve().parents[1] / "desktop" / "icon.png"


def chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def pixel(x: int, y: int) -> tuple[int, int, int]:
    margin = 36
    if x < margin or y < margin or x >= SIZE - margin or y >= SIZE - margin:
        return (244, 247, 250)
    if 96 <= x <= 416 and 88 <= y <= 424:
        if 128 <= x <= 384 and (140 <= y <= 168 or 210 <= y <= 238 or 280 <= y <= 308 or 350 <= y <= 378):
            return (255, 255, 255)
        return (26, 79, 134)
    return (231, 238, 245)


def main() -> None:
    raw = bytearray()
    for y in range(SIZE):
        raw.append(0)
        for x in range(SIZE):
            raw.extend(pixel(x, y))
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(png)


if __name__ == "__main__":
    main()
