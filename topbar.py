#!/usr/bin/env python3
"""The top row of the panel's other tabs (settings, terminals): the player's pop out, fullscreen, terminal and close buttons, near
their places. It runs in a one row window docked there (tabguard.py). Pop out / put back is the player's; for the others
tabguard.py does what's clicked: the close button closes that tab, not the panel."""
import base64, fcntl, os, re, select, signal, struct, subprocess, sys, termios, tty

HERE = os.path.dirname(os.path.abspath(__file__))
MOUSE = re.compile(r"\x1b\[<(\d+);(-?\d+);(-?\d+)([Mm])")

def colors():
    """The theme's main and accent colors, as chosen now (music-viz writes them for the panel's scripts)."""
    found = {k: os.environ.get(k) or v for k, v in (("MUSICVIZ_MAIN", "255;94;241"), ("MUSICVIZ_ACCENT", "94;241;255"))}
    try:
        path = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "music-viz", "colors")
        with open(path, encoding="utf-8") as f:
            for line in f:
                k, _, v = line.strip().partition("=")
                if k in found and re.fullmatch(r"\d+;\d+;\d+", v): found[k] = v
    except (OSError, UnicodeDecodeError): pass
    return found["MUSICVIZ_MAIN"], found["MUSICVIZ_ACCENT"]

def size():
    """(columns, pixels per column)"""
    _, cols, wide, _ = struct.unpack("HHHH", fcntl.ioctl(sys.stdout.fileno(), termios.TIOCGWINSZ, b"\0" * 8))
    return cols, max(1, wide // max(1, cols))

def buttons():
    """[(what, icon, cells in from the right)] as the player has them now (nowplaying.sh): the close button while pinned, popped out too."""
    popped = os.path.exists(os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "music-viz-panel", "popped"))
    pinned = os.environ.get("MUSICVIZ_PINNED") == "1"
    if not pinned:
        try:
            rules = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "kwinrulesrc")
            with open(rules, encoding="utf-8") as f: pinned = "wmclass=pinned-music" in f.read().splitlines()
        except (OSError, UnicodeDecodeError): pass
    if "loose" in sys.argv[1:]:                   # a tab pulled out into a window of its own: back into the panel instead
        shown = [("back", "\uf08d"), ("term", "\uf120"), ("close", "\uf00d")]
    else: shown = [("pop", "\uf08d" if popped else "\uf08e"), ("term", "\uf120")] + ([("close", "\uf00d")] if pinned else [])
    # the window's Needle Drop player (shown, or made), and the settings, on tabs that aren't them (tabguard.py says)
    shown[1:1] = [("player", "\uf8d9")] if "player" in sys.argv[1:] else []
    if "gear" in sys.argv[1:]: shown.insert(next(n for n, b in enumerate(shown) if b[0] == "term") + 1, ("gear", "\uf013"))
    shown.insert(next(n for n, b in enumerate(shown) if b[0] == "term"), ("full", "\uf066" if "big" in sys.argv[1:] else "\uf065"))
    return [(what, icon, 4 * (len(shown) - n)) for n, (what, icon) in enumerate(shown)]

def button_at(column, cols):
    return next((what for what, _, back in buttons() if cols - back <= column < cols - back + 2), None)

def drawn(over, cols, main, accent):
    out = ["\x1b[?25l\x1b[H\x1b[2K"]
    for what, icon, back in buttons():
        if cols < back: continue
        under = f"\x1b[4m\x1b[58:2::{accent.replace(';', ':')}m" if what == over else ""      # (as the player's icons under the mouse)
        out.append(f"\x1b[1;{cols - back + 1}H\x1b[38;2;{main}m{under}{icon} \x1b[0m")
    return "".join(out)

def run():
    fd = sys.stdin.fileno(); tty.setraw(fd)
    signal.signal(signal.SIGWINCH, lambda *a: None)
    sys.stdout.write("\x1b[?1003h\x1b[?1006h\x1b[?1016h\x1b]22;default\x1b\\")      # the mouse, in pixels: so it's told when it leaves
    over, shown, presses = None, "", 0
    while True:
        cols, wide = size()
        now = drawn(over, cols, *colors())
        if now != shown: shown = now; sys.stdout.write(now)
        sys.stdout.flush()
        if not select.select([fd], [], [], 1)[0]: continue
        data = os.read(fd, 4096)
        if not data: return
        for m in MOUSE.finditer(data.decode("utf-8", "replace")):
            b, x = int(m.group(1)), int(m.group(2))
            at = None if b & 256 else button_at(x // wide, cols)
            if (at is None) != (over is None): sys.stdout.write(f"\x1b]22;{'pointer' if at else 'default'}\x1b\\")
            over = at
            if b == 0 and m.group(4) == "m" and at == "pop":      # as the player's button does it
                subprocess.Popen([os.path.join(HERE, "musicviz-url.sh"), "musicviz://pop/toggle"], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            elif b == 0 and m.group(4) == "m" and at:      # let go on a button
                presses += 1
                sys.stdout.write(f"\x1b]1337;SetUserVar=music_viz_press={base64.b64encode(f'{at} {presses}'.encode()).decode()}\x07")

if __name__ == "__main__": run()
