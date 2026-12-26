"""Generate a crisp 256x256 PNG avatar for WindLeaf Steady Alpha (pure Python stdlib)."""

from __future__ import annotations

import math
from pathlib import Path
import struct
import zlib


def _chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def render_avatar(out_path: Path, size: int = 256) -> None:
    rows = bytearray()
    cx, cy = size * 0.5, size * 0.5
    for y in range(size):
        rows.append(0)  # PNG filter type 0
        ny = (y - cy) / (size * 0.5)
        for x in range(size):
            nx = (x - cx) / (size * 0.5)
            r = math.hypot(nx, ny)

            # Deep obsidian-navy radial background
            bg_t = max(0.0, min(1.0, r))
            red = int(10 + 14 * (1.0 - bg_t))
            green = int(18 + 28 * (1.0 - bg_t))
            blue = int(34 + 44 * (1.0 - bg_t))

            # Subtle concentric radar rings
            if abs(r - 0.78) < 0.015 or abs(r - 0.52) < 0.010:
                red, green, blue = 38, 92, 118

            # Emerald upward equity curve (steady MPPM ramp)
            px = x / (size - 1)
            curve_y = 0.74 - 0.46 * (px ** 0.88) - 0.03 * math.sin(px * 10.0)
            py = y / (size - 1)
            dist = abs(py - curve_y)
            if 0.14 <= px <= 0.86:
                if dist < 0.022:
                    red, green, blue = 52, 232, 168
                elif py > curve_y and py < 0.78 and r < 0.84:
                    alpha = max(0.0, 0.28 - (py - curve_y) * 0.7)
                    red = int(red * (1 - alpha) + 32 * alpha)
                    green = int(green * (1 - alpha) + 210 * alpha)
                    blue = int(blue * (1 - alpha) + 150 * alpha)

            # Outer crisp teal rim
            if 0.88 <= r <= 0.93:
                red, green, blue = 52, 211, 153

            rows.extend((max(0, min(255, red)), max(0, min(255, green)), max(0, min(255, blue))))

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(rows), level=9)
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")
    out_path.write_bytes(png)


if __name__ == "__main__":
    target = Path(__file__).resolve().parent / "avatar.png"
    render_avatar(target)
    print(f"Wrote {target} ({target.stat().st_size} bytes)")
