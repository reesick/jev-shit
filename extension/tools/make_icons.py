"""Generate the extension icons (no dependencies): the JEV signal line on a rounded green tile."""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "icons"
# The Jev Lab logo path, in a 32 x 32 box.
PATH = [(6, 21), (12, 11), (17, 17), (20.5, 12), (26, 21)]
BG, FG = (52, 211, 153), (6, 20, 14)


def _seg_dist(px: float, py: float, a: tuple[float, float], b: tuple[float, float]) -> float:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def render(size: int) -> bytes:
    scale = size / 32.0
    radius = 7.0 * scale
    half = 1.4 * scale  # half stroke width
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            tile = line = 0.0
            for sy in range(4):  # 4x4 supersampling for clean edges
                for sx in range(4):
                    px, py = x + (sx + 0.5) / 4, y + (sy + 0.5) / 4
                    cx = min(max(px, radius), size - radius)
                    cy = min(max(py, radius), size - radius)
                    if math.hypot(px - cx, py - cy) > radius:
                        continue
                    tile += 1 / 16
                    d = min(
                        _seg_dist(px / scale, py / scale, PATH[i], PATH[i + 1])
                        for i in range(len(PATH) - 1)
                    )
                    if d * scale <= half:
                        line += 1 / 16
            k = line / tile if tile else 0.0
            rgb = [int(BG[i] * (1 - k) + FG[i] * k) for i in range(3)]
            row += bytes([*rgb, int(255 * tile)])
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return (
            struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for s in (16, 48, 128):
        (OUT / f"icon{s}.png").write_bytes(render(s))
        print("wrote", OUT / f"icon{s}.png")


if __name__ == "__main__":
    main()
