#!/usr/bin/env python3
"""The music sources: the buttons under "Nothing playing", and the name, icon and color of the source line under a
track. Each is a <name>.source file, settings as in a theme ("key = value"):
  name     what its button and the source line say (the browser's: your browser's own name if not set)
  icon     one Nerd Font icon
  color    its brand color, #rrggbb (with brand_colors = off: the theme's accent color instead)
  row      streaming (the first row of buttons) or apps (the second)
  open     what its button does:
             spotify | soundcloud | youtube | elisa | browser    the panel's own ways of opening these
             app <command or macOS bundle id> [<window class>]   starts the app, or brings it forward. Hidden while
                                                                 the app isn't installed
             site <https page>                                   its tab (one of sites) if one is open, else the page
                                                                 in your browser
             command <command line>                              runs it
  sites    pages that are this source while they play, separated by spaces (music.apple.com)
  players  players that are this source, by the name playerctl -l gives (spotify, elisa)
Which buttons show, and in which order, is the sources setting in your config. music-viz looks for each in
~/.config/music-viz/sources (yours: a copy of a built-in one there changes it), then its own sources, then its
optional ones (sources/optional: web players, off unless you add them to the setting).
  sources.py list [<names>]   every source, enabled or not: name, label, icon, color (r;g;b), row, sites, players,
                              shown (1: a button in the menu), separated by \x1f (bash's read keeps empty ones). <names>: the setting (default: its
                              default)
  sources.py get <name> <key> one setting of a source
  sources.py hosts <name>     its sites, one a line"""
import os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.realpath(__file__))
MAC = sys.platform == "darwin"
CONFDIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "music-viz")
SHARE = os.environ.get("MUSICVIZ_SHARE") or HERE
DIRS = [os.path.join(CONFDIR, "sources"), os.path.join(SHARE, "sources"), os.path.join(SHARE, "sources", "optional")]
DEFAULT = "spotify soundcloud youtube music browser" if MAC else "spotify soundcloud youtube elisa browser"
KEYS = ("name", "icon", "color", "row", "open", "sites", "players")
HEX = re.compile(r"#[0-9A-Fa-f]{6}")
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")

def path_of(name):
    if not NAME.fullmatch(name): return None
    return next((p for p in (os.path.join(d, name + ".source") for d in DIRS) if os.path.isfile(p)), None)

def read(path):
    src = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = re.match(r"\s*([a-z]+)\s*=\s*(.*?)\s*$", line)
                if m and m.group(1) in KEYS and not line.lstrip().startswith("#"): src[m.group(1)] = m.group(2)
    except (OSError, UnicodeDecodeError): return None
    src["row"] = "apps" if src.get("row") == "apps" else "streaming"
    if not HEX.fullmatch(src.get("color", "")): src["color"] = ""
    src["icon"] = (src.get("icon") or "")[:2].strip()      # (none: a music note; the browser: its own)
    return src

def every():
    """name -> source, of every .source file there is (yours first)."""
    out = {}
    for d in DIRS:
        try: names = sorted(os.listdir(d))
        except OSError: continue
        for f in names:
            n = f[:-7]
            if f.endswith(".source") and NAME.fullmatch(n) and n not in out:
                s = read(os.path.join(d, f))
                if s is not None: out[n] = s
    return out

def installed(src):
    """Whether its button can do anything here: an app that isn't installed (or a macOS-only one on Linux) has none."""
    how = (src.get("open") or "").split()
    if not how or how[0] != "app" or len(how) < 2: return True
    what = how[1]
    if MAC:
        if "." not in what: return bool(shutil.which(what))
        try:
            r = subprocess.run(["mdfind", f"kMDItemCFBundleIdentifier == '{what}'"], capture_output=True, text=True, timeout=3)
            return bool(r.stdout.strip())
        except (OSError, subprocess.TimeoutExpired): return True
    if what.startswith("com.apple."): return False
    if shutil.which(what): return True
    if shutil.which("flatpak"):      # (a Flatpak: its id, or a program of that name)
        try:
            r = subprocess.run(["flatpak", "list", "--app", "--columns=application"], capture_output=True, text=True, timeout=3)
            return any(a == what or a.lower().endswith("." + what.lower()) for a in r.stdout.split())
        except (OSError, subprocess.TimeoutExpired): pass
    return False

def rgb(h): return ";".join(str(int(h[i:i + 2], 16)) for i in (1, 3, 5)) if HEX.fullmatch(h or "") else ""

def clean(t): return re.sub(r"[\t\n\r]", " ", t or "")

def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "list":
        names = (argv[2] if len(argv) > 2 and argv[2].strip() else DEFAULT).split()
        allof = every(); shown = [n for n in dict.fromkeys(names) if n in allof and installed(allof[n])]
        for n in shown + [n for n in allof if n not in shown]:
            s = allof[n]
            print("\x1f".join(clean(x) for x in (n, s.get("name") or "", s["icon"], rgb(s["color"]), s["row"],
                                                s.get("sites") or "", s.get("players") or "", "1" if n in shown else "0")))
        return 0
    if cmd in ("get", "hosts") and len(argv) > 2:
        p = path_of(argv[2]); s = read(p) if p else None
        if s is None: return 1
        if cmd == "hosts": print("\n".join((s.get("sites") or "").split())); return 0
        if len(argv) > 3 and argv[3] in KEYS and s.get(argv[3]): print(s[argv[3]]); return 0
        return 1
    sys.stdout.write(__doc__ + "\n"); return 2

if __name__ == "__main__":
    sys.exit(main(sys.argv))
