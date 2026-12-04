#!/usr/bin/env python3
"""Pins the panel with a KWin window rule, and pops it out (KDE Plasma only).
  pin.py pin <corner or center> <width> <height>  |  pin.py unpin
  pin.py toggle   pops the panel out, or puts it back:
                    pinned: the rule lets go of it, to move it around above everything; then it's pinned again
                    not pinned: an ordinary window, which is only kept above the others (no rule needed)
  pin.py full     the pinned panel straight to fullscreen, popped out as it goes; unfull leaves that for popped out,
                  pinback for pinned again
  pin.py under    lets other windows over the panel while it's popped out; pin.py over ends that
  pin.py home     puts it back if it's popped out (whenever the panel starts or ends)
Written for Plasma 6.8 with one screen at 100% scale. Unknown: older Plasma versions, scaled
displays and multiple monitors (see Compatibility in the README)."""
import json, os, re, shutil, subprocess, sys, tempfile, time
CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right", "center")
NAME = "music-viz"                                  # our group in kwinrulesrc
WINDOW = "pinned-music"                           # its window class
POPPED = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "music-viz-panel", "popped")     # for the panel's icon
FILE = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "kwinrulesrc")

def die(msg): sys.exit("music-viz: " + msg)

def screen():
    """(x, y, width, height) of the primary screen, in the units KWin rules use."""
    try: d = json.loads(subprocess.run(["kscreen-doctor", "-j"], capture_output=True, text=True, timeout=10).stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired): die("couldn't read the screen layout (kscreen-doctor)")
    on = [o for o in d.get("outputs", []) if o.get("enabled") and o.get("connected")]
    if not on: die("no screen found")
    o = min(on, key=lambda o: o.get("priority") or 99); s = o.get("scale") or 1
    return o["pos"]["x"], o["pos"]["y"], round(o["size"]["width"] / s), round(o["size"]["height"] / s)

def load():
    """[[header line or "", [lines]], ...] of kwinrulesrc."""
    out = [["", []]]
    if os.path.exists(FILE):
        for line in open(FILE, encoding="utf-8").read().splitlines():
            if re.match(r"\[.*\]$", line): out.append([line, []])
            else: out[-1][1].append(line)
    return out

def save(groups, backup=True):
    text = "\n".join("\n".join(([h] if h else []) + [x for x in lines]) for h, lines in groups if h or lines).strip() + "\n"
    if backup and os.path.exists(FILE): shutil.copy2(FILE, FILE + ".bak-music-viz")
    tmp = FILE + ".music-viz.tmp"
    with open(tmp, "w", encoding="utf-8") as f: f.write(text)
    os.replace(tmp, FILE)

def names(value, name=NAME): return [n for n in value.split(",") if n and n != name]

def ours(groups):
    """Our rule: the one music-viz --pin made, or else one made by hand for the panel's window class."""
    mine = lambda g: any(l.strip() == f"wmclass={WINDOW}" for l in g[1])
    return next((g for g in groups if g[0] == f"[{NAME}]"), None) or next((g for g in groups if g[0] and g[0] != "[General]" and mine(g)), None)

def listed(groups, add, name=NAME):
    """Adds or removes our rule in [General]: newer Plasma keeps an Order list, older ones rules + count."""
    g = next((g for g in groups if g[0] == "[General]"), None)
    if not g: g = ["[General]", []]; groups.insert(1, g)
    old = dict(l.split("=", 1) for l in g[1] if "=" in l)
    new = dict(old)
    keys = [k for k in ("Order", "rules") if k in old] or (["Order", "rules"] if add else [])
    for k in keys: new[k] = ",".join(names(old.get(k, ""), name) + ([name] if add else []))
    if "rules" in new: new["count"] = str(len(names(new["rules"], name)) + add)
    g[1][:] = [f"{k}={v}" for k, v in new.items()] + [""]

def call(*args):
    """Calls KWin; returns its answer, or None."""
    try: r = subprocess.run(["busctl", "--user", "--timeout=5", "call", "org.kde.KWin", *args], capture_output=True, text=True, timeout=8)
    except (OSError, subprocess.TimeoutExpired): return None
    return None if r.returncode else r.stdout.strip()

def reload():
    if call("/KWin", "org.kde.KWin", "reconfigure") is None: print("music-viz: log out and back in to apply it (couldn't reach KWin)")

def script(body, pause=0.5):
    """Runs a script in KWin, with w being the panel's window."""
    name = f"music-viz-{os.getpid()}"
    with tempfile.NamedTemporaryFile("w", suffix=".js") as f:
        f.write(f'for (const w of workspace.windowList()) if (w.resourceClass == "{WINDOW}") {{ {body} }}\n'); f.flush()
        n = call("/Scripting", "org.kde.kwin.Scripting", "loadScript", "ss", f.name, name)       # "i <number>"
        if not n: return
        call(f"/Scripting/Script{n.split()[-1]}", "org.kde.kwin.Script", "run"); time.sleep(pause)
        call("/Scripting", "org.kde.kwin.Scripting", "unloadScript", "s", name)

def mark(popped):
    try:
        if popped: os.makedirs(os.path.dirname(POPPED), 0o700, exist_ok=True); open(POPPED, "w").close()
        else: os.unlink(POPPED)
    except OSError: pass
    try: os.unlink(UNDER)
    except OSError: pass

def chosen(name, default):
    """Where among other windows, as set (layer_pinned, layer_popped: music-viz writes them for the scripts)."""
    try:
        path = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "music-viz", "colors")
        with open(path, encoding="utf-8") as f: value = next((l.split("=", 1)[1].strip() for l in f if l.startswith(f"MUSICVIZ_LAYER_{name}=")), default)
    except (OSError, UnicodeDecodeError): value = default
    return value if value in ("below", "normal", "above") else default

PINNED, LOOSE = chosen("PINNED", "below"), chosen("POPPED", "above")
def stacked(where): return {"below": "true" if where == "below" else "false", "above": "true" if where == "above" else "false"}

# what popping out changes in the rule (1: leave alone, 2: force); the position and size stay in it
HELD = {"positionrule": "2", "sizerule": "2", "decorationpolicyrule": "2", **stacked(PINNED)}
FREE = {"positionrule": "1", "sizerule": "1", "decorationpolicyrule": "1", **stacked(LOOSE),
        "layer": "popup" if LOOSE == "above" else "normal", "layerrule": "2"}
CENTER = """const s = workspace.clientArea(KWin.PlacementArea, w), g = w.frameGeometry;
  w.frameGeometry = {x: s.x + Math.round((s.width - g.width) / 2), y: s.y + Math.round((s.height - g.height) / 2), width: g.width, height: g.height};
  w.noBorder = false; workspace.raiseWindow(w);"""

NORMAL = "w.keepAbove = w.keepBelow = w.skipTaskbar = w.skipPager = w.skipSwitcher = w.onAllDesktops = w.noBorder = false;"

UNDER = os.path.join(os.path.dirname(POPPED), "under")      # other windows may cover it (see layer)

def out(g): return "layer=popup" in g[1] or "layer=normal" in g[1]      # only set by FREE and layer(), so a rule edited by hand is left alone

def change(groups, g, keys):
    d = dict(l.split("=", 1) for l in g[1] if "=" in l)
    for k in ("layer", "layerrule"): d.pop(k, None)
    d.update(keys); g[1][:] = [f"{k}={v}" for k, v in d.items()]
    save(groups, backup=False); reload()

def toggle(groups, g):
    if not g:
        on = not os.path.exists(POPPED); js = "true" if on else "false"
        above, below = ("true" if on and LOOSE == w else "false" for w in ("above", "below"))
        script(f"w.keepAbove = {above}; w.keepBelow = {below}; w.onAllDesktops = {js};" + (" workspace.raiseWindow(w);" if on else "")); mark(on)
    elif not out(g): change(groups, g, FREE); mark(True); time.sleep(0.3); script(CENTER)
    else: home(groups, g)

def home(groups, g):
    mark(False)
    if g and out(g): change(groups, g, HELD)

def full(groups, g):
    """Fullscreen in one step from pinned: let go by the rule, and filling the screen at once (not popped out first,
    where it would show on its way)."""
    if g and not out(g): change(groups, g, FREE); mark(True)
    script("w.fullScreen = true; w.noBorder = false; workspace.raiseWindow(w);", 0.1)

def kept(g):
    """The panel's pinned place and size, from its rule: x, y, width, height."""
    d = dict(l.split("=", 1) for l in g[1] if "=" in l)
    return tuple(int(v) for k in ("position", "size") for v in d[k].split(","))

# Out of fullscreen in one move each: where it's going is said in the same script, so it doesn't stop somewhere between.
def unfull(groups, g):      # popped out as its button leaves it: with a title bar, in the middle
    _, _, wide, high = kept(g)
    script("w.fullScreen = false; const s = workspace.clientArea(KWin.PlacementArea, w); "
           f"w.frameGeometry = {{x: s.x + Math.round((s.width - {wide}) / 2), y: s.y + Math.round((s.height - {high}) / 2), width: {wide}, height: {high}}}; "
           "w.noBorder = false; workspace.raiseWindow(w);", 0.1)

def pinback(groups, g):     # straight back to being pinned
    x, y, wide, high = kept(g)
    script(f"w.fullScreen = false; w.noBorder = true; w.frameGeometry = {{x: {x}, y: {y}, width: {wide}, height: {high}}};", 0.1)
    home(groups, g)

def layer(groups, g, under):
    if under == os.path.exists(UNDER) or LOOSE != "above": return
    if under:
        if not os.path.exists(POPPED): return
        open(UNDER, "w").close()
    else: os.unlink(UNDER)
    if not os.path.exists(POPPED): return
    if not g: script(f"w.keepAbove = {'false' if under else 'true'};")
    elif out(g): change(groups, g, {"above": "false" if under else "true", "layer": "normal" if under else "popup", "layerrule": "2"})

def apply(groups, g):
    """The rule music-viz made, brought to where the panel is set to be while pinned."""
    if not g or g[0] != f"[{NAME}]" or out(g): return
    now = dict(l.split("=", 1) for l in g[1] if "=" in l)
    if any(now.get(k) != v for k, v in stacked(PINNED).items()): change(groups, g, stacked(PINNED) | {"aboverule": "2", "belowrule": "2"})

def main(args):
    if "KDE" not in os.environ.get("XDG_CURRENT_DESKTOP", ""): die("--pin, --unpin and --pop need KDE Plasma")
    groups = load(); rule = ours(groups)
    if args[0] in ("under", "over"): return layer(groups, rule, args[0] == "under")
    if args[0] == "apply": return apply(groups, rule)
    if args[0] in (does := {"toggle": toggle, "home": home, "full": full, "unfull": unfull, "pinback": pinback}): return does[args[0]](groups, rule)
    if args[0] == "unpin":
        if not rule: die("not pinned")
    else:
        corner = args[1]
        if corner not in CORNERS: die("choose a place: " + ", ".join(CORNERS))
        x, y, sw, sh = screen(); w, h = min(int(args[2]), sw), min(int(args[3]), sh)
        if corner == "center": x += (sw - w) // 2; y += (sh - h) // 2
        if "right" in corner: x += sw - w
        if "bottom" in corner: y += sh - h
    if rule and rule[0] != f"[{NAME}]":                       # one made by hand: --pin replaces it, --unpin takes it away
        groups.remove(rule); listed(groups, False, rule[0][1:-1])
    groups = [g for g in groups if g[0] != f"[{NAME}]"]
    listed(groups, args[0] == "pin")
    if args[0] == "pin":
        rule = {"Description": "music-viz (made by music-viz --pin)", "wmclass": WINDOW, "wmclassmatch": 1,
                "wmclasscomplete": "false", "types": 1, "position": f"{x},{y}", "size": f"{w},{h}", "desktops": ""}
        for k, v in (*stacked(PINNED).items(), ("minimize", "false"), ("skippager", "true"),
                     ("skipswitcher", "true"), ("skiptaskbar", "true"), ("fsplevel", "4"), ("decorationpolicy", "none")):
            rule[k] = v
        for k in ("position", "size", "desktops", "above", "below", "minimize", "skippager", "skipswitcher",
                  "skiptaskbar", "fsplevel", "decorationpolicy"): rule[k + "rule"] = 2      # 2 = force
        groups.append([f"[{NAME}]", [f"{k}={v}" for k, v in rule.items()]])
    save(groups); reload(); mark(False)
    if args[0] == "unpin": time.sleep(0.3); script(NORMAL)           # a running panel keeps what the rule gave it
    print("music-viz: pinned to " + args[1] if args[0] == "pin" else "music-viz: unpinned")

main(sys.argv[1:])
