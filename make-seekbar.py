#!/usr/bin/env python3
"""make-seekbar.py <cells> <dir>: draws the progress bar of the now-playing panel, <cells> cells of 10x20 px
wide, as <dir>/<cells>.png and <dir>/<cells>-knob.png (while dragging). Each picture is two bars wide, played
part left, rest right: the panel shows a one-bar-wide cut of it, so the bar can end on any pixel.
Over it, while the mouse is on the bar (panel-mouse.py): <cells>-ahead.png, light up to the mouse, and on top of that
<cells>-played.png, the played part again, so the light shows only ahead of it: <cells>-dot.png, with the dot where
the song is, like the bar of Spotify's player."""
import os, struct, sys, zlib
n, out = int(sys.argv[1]), sys.argv[2]
W, H, R, CY, SS = n * 20, 20, 4.9, 10.5, 8           # like make-volbar.py
color = lambda k, v: tuple(int(n) for n in (os.environ.get(k) or v).split(";"))
PINK, GREY = color("MUSICVIZ_MAIN", "255;94;241"), color("MUSICVIZ_DIM", "120;120;140")
SOFT = tuple(round(p * .3 + g * .7) for p, g in zip(PINK, GREY))      # the light bar: a little way from the rest
HEAVY, LIGHT = (9, 12), (9, 11)
MID = W // 2

def png(knob, left=PINK, right=GREY):
    rows = bytearray()
    for y in range(H):
        pink = bytes((*left, 255)) if left and HEAVY[0] <= y < HEAVY[1] else bytes(4)
        grey = bytes((*right, 255)) if right and LIGHT[0] <= y < LIGHT[1] else bytes(4)
        row = bytearray(pink * MID + grey * MID)
        for x in range(MID - 6, MID + 6) if knob else ():
            a = sum((x + (i + .5) / SS - MID) ** 2 + (y + (j + .5) / SS - CY) ** 2 <= R * R for i in range(SS) for j in range(SS)) / SS / SS
            if a:
                old = row[x * 4:x * 4 + 4]; b = old[3] / 255 * (1 - a); t = a + b
                row[x * 4:x * 4 + 4] = bytes((*(round((p * a + o * b) / t) for p, o in zip(PINK, old)), round(t * 255)))
        rows += b"\0" + row
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 6, 0, 0, 0)) \
        + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b"")

os.makedirs(out, exist_ok=True)
for name, pic in ((f"{n}-ahead.png", (False, SOFT, None)), (f"{n}-played.png", (False, PINK, None)), (f"{n}-dot.png", (True, PINK, None)),
                  (f"{n}-knob.png", (True,)), (f"{n}.png", (False,))):     # the plain one last: it means "ready"
    t = os.path.join(out, "." + name)
    with open(t, "wb") as f: f.write(png(*pic))
    os.replace(t, os.path.join(out, name))
