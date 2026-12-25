#!/usr/bin/env python3
"""Генерирует иконку приложения Portal WG (1024x1024 PNG, без альфа-канала).

Запуск из корня репозитория:
    python3 scripts/generate-icon.py
"""

import math
import os
import struct
import zlib

SIZE = 1024
OUTPUT = "Sources/PortalWG/Assets.xcassets/AppIcon.appiconset/AppIcon-1024.png"


def lerp(a, b, t):
    return a + (b - a) * t


def clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


def smoothstep(edge0, edge1, x):
    t = clamp((x - edge0) / (edge1 - edge0))
    return t * t * (3.0 - 2.0 * t)


def gradient(t):
    """Диагональный градиент: тёмно-синий -> насыщенный синий -> фиолетовый."""
    stops = [
        (0.00, (8, 13, 42)),
        (0.45, (27, 48, 160)),
        (0.78, (78, 62, 214)),
        (1.00, (126, 64, 245)),
    ]
    for index in range(len(stops) - 1):
        t0, c0 = stops[index]
        t1, c1 = stops[index + 1]
        if t <= t1:
            k = smoothstep(t0, t1, t)
            return (
                lerp(c0[0], c1[0], k),
                lerp(c0[1], c1[1], k),
                lerp(c0[2], c1[2], k),
            )
    return stops[-1][1]


def rounded_segment_distance(px, py, ax, ay, bx, by, half_width):
    vx, vy = bx - ax, by - ay
    wx, wy = px - ax, py - ay
    length_sq = vx * vx + vy * vy
    t = clamp((wx * vx + wy * vy) / length_sq)
    cx, cy = ax + vx * t, ay + vy * t
    return math.hypot(px - cx, py - cy) - half_width


def main():
    cx, cy = 512.0, 540.0
    radius = 218.0
    stroke_half = 30.0
    gap_half_angle = math.radians(39.0)
    bar_top = cy - radius - 26.0
    bar_bottom = cy - 6.0
    bar_half = 29.0

    cap_right = (cx + radius * math.sin(gap_half_angle), cy - radius * math.cos(gap_half_angle))
    cap_left = (cx - radius * math.sin(gap_half_angle), cy - radius * math.cos(gap_half_angle))

    glyph_color = (246, 249, 255)
    glow_color = (56, 214, 245)

    rows = []
    for y in range(SIZE):
        row = bytearray()
        py = y + 0.5
        for x in range(SIZE):
            px = x + 0.5

            # Фон.
            t = clamp((x + y) / (2.0 * (SIZE - 1)))
            r, g, b = gradient(t)

            # Мягкое бирюзовое свечение в верхней левой части.
            d_glow = math.hypot(px - 380.0, py - 360.0)
            glow = max(0.0, 1.0 - d_glow / 520.0)
            glow = glow * glow * 0.42
            r = lerp(r, glow_color[0], glow * 0.55)
            g = lerp(g, glow_color[1], glow * 0.55)
            b = lerp(b, glow_color[2], glow * 0.55)

            # Затемнение по краям (виньетка).
            edge = math.hypot((px - 512.0) / 512.0, (py - 512.0) / 512.0)
            vignette = 1.0 - 0.22 * smoothstep(0.62, 1.25, edge)
            r *= vignette
            g *= vignette
            b *= vignette

            # Свечение вокруг символа питания.
            d_ring = abs(math.hypot(px - cx, py - cy) - radius) - stroke_half
            angle = math.atan2(px - cx, -(py - cy))
            if abs(angle) < gap_half_angle:
                d_ring = 1e9
            d_cap_right = math.hypot(px - cap_right[0], py - cap_right[1]) - stroke_half
            d_cap_left = math.hypot(px - cap_left[0], py - cap_left[1]) - stroke_half
            d_bar = rounded_segment_distance(px, py, cx, bar_top, cx, bar_bottom, bar_half)
            glyph_distance = min(d_ring, d_cap_right, d_cap_left, d_bar)

            halo = clamp(1.0 - max(0.0, glyph_distance) / 110.0)
            halo = halo * halo * 0.55
            if halo > 0.0:
                r = lerp(r, 150.0, halo * 0.55)
                g = lerp(g, 220.0, halo * 0.55)
                b = lerp(b, 255.0, halo * 0.55)

            # Заливка символа с антиалиасингом.
            coverage = clamp(0.5 - glyph_distance)
            if coverage > 0.0:
                r = lerp(r, glyph_color[0], coverage)
                g = lerp(g, glyph_color[1], coverage)
                b = lerp(b, glyph_color[2], coverage)

            row.append(int(clamp(r, 0, 255)))
            row.append(int(clamp(g, 0, 255)))
            row.append(int(clamp(b, 0, 255)))
        rows.append(row)

    raw = b"".join(b"\x00" + bytes(row) for row in rows)

    def chunk(tag, data):
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )

    directory = os.path.dirname(OUTPUT)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(OUTPUT, "wb") as handle:
        handle.write(png)
    print("OK:", OUTPUT, len(png), "bytes")


if __name__ == "__main__":
    main()
