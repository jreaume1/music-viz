#!/usr/bin/env python3
"""make-volbar.py <dir>: draws the volume bar of the now-playing panel as <dir>/0.png ... <dir>/100.png.
Same line and dot as the text version (━━●──), but the dot can sit on any pixel. 9x1 cells of 10x20 px."""
import os, struct, sys, zlib
W, H, R, CY, SS = 90, 20, 4.9, 10.5, 8       # size, dot radius and centre, samples per pixel and axis
color = lambda k, v: tuple(int(n) for n in (os.environ.get(k) or v).split(";"))
PINK, GREY = color("MUSICVIZ_MAIN", "255;94;241"), color("MUSICVIZ_DIM", "120;120;140")
HEAVY, LIGHT = (9, 12), (9, 11)              # pixel rows of the line left and right of the dot

def pixels(v):
    cx = 5 + v * (W - 10) / 100
    for y in range(H):
        yield 0                               # PNG row filter: none
        for x in range(W):
            n = 0
            if abs(x + .5 - cx) < R + 1 and abs(y + .5 - CY) < R + 1:
                n = sum((x + (i + .5) / SS - cx) ** 2 + (y + (j + .5) / SS - CY) ** 2 <= R * R for i in range(SS) for j in range(SS))
            dot = n / SS / SS
            left = max(0., min(1., cx - x))   # how much of this pixel lies left of the dot's centre
            pink = left if HEAVY[0] <= y < HEAVY[1] else 0.
            grey = 1 - left if LIGHT[0] <= y < LIGHT[1] else 0.
            pink = max(dot, pink * (1 - dot) + dot); grey *= 1 - dot
            a = min(1., pink + grey)
            yield from (round((p * pink + g * grey) / (pink + grey)) if a else 0 for p, g in zip(PINK, GREY))
            yield round(a * 255)

def png(v):
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 6, 0, 0, 0)) \
        + chunk(b"IDAT", zlib.compress(bytes(pixels(v)), 9)) + chunk(b"IEND", b"")

out = sys.argv[1]; os.makedirs(out, exist_ok=True)
for v in range(101):
    t = os.path.join(out, f".{v}.tmp")
    with open(t, "wb") as f: f.write(png(v))
    os.replace(t, os.path.join(out, f"{v}.png"))
