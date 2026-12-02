#!/usr/bin/env python3
"""Adds or removes the KWin window rule that pins the panel (KDE Plasma only).
  pin.py pin <corner> <width> <height>  |  pin.py unpin
Written for Plasma 6.8 with one screen at 100% scale. Unknown: older Plasma versions, scaled
displays and multiple monitors (see Compatibility in the README)."""
import json, os, re, shutil, subprocess, sys
CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right")
NAME = "music-viz"                                  # our group in kwinrulesrc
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

def save(groups):
    text = "\n".join("\n".join(([h] if h else []) + [x for x in lines]) for h, lines in groups if h or lines).strip() + "\n"
    if os.path.exists(FILE): shutil.copy2(FILE, FILE + ".bak-music-viz")
    tmp = FILE + ".music-viz.tmp"
    with open(tmp, "w", encoding="utf-8") as f: f.write(text)
    os.replace(tmp, FILE)

def names(value): return [n for n in value.split(",") if n and n != NAME]

def listed(groups, add):
    """Adds or removes our rule in [General]: newer Plasma keeps an Order list, older ones rules + count."""
    g = next((g for g in groups if g[0] == "[General]"), None)
    if not g: g = ["[General]", []]; groups.insert(1, g)
    old = dict(l.split("=", 1) for l in g[1] if "=" in l)
    new = dict(old)
    keys = [k for k in ("Order", "rules") if k in old] or (["Order", "rules"] if add else [])
    for k in keys: new[k] = ",".join(names(old.get(k, "")) + ([NAME] if add else []))
    if "rules" in new: new["count"] = str(len(names(new["rules"])) + add)
    g[1][:] = [f"{k}={v}" for k, v in new.items()] + [""]

def reload():
    qd = shutil.which("qdbus6") or shutil.which("qdbus-qt6")
    if not qd or subprocess.run([qd, "org.kde.KWin", "/KWin", "org.kde.KWin.reconfigure"], capture_output=True).returncode:
        print("music-viz: log out and back in to apply it (couldn't reach KWin)")

def main(args):
    if "KDE" not in os.environ.get("XDG_CURRENT_DESKTOP", ""): die("--pin and --unpin need KDE Plasma")
    groups = load()
    if args[0] == "unpin":
        if not any(g[0] == f"[{NAME}]" for g in groups): die("not pinned")
    else:
        corner = args[1]
        if corner not in CORNERS: die("choose a corner: " + ", ".join(CORNERS))
        x, y, sw, sh = screen(); w, h = min(int(args[2]), sw), min(int(args[3]), sh)
        if "right" in corner: x += sw - w
        if "bottom" in corner: y += sh - h
    groups = [g for g in groups if g[0] != f"[{NAME}]"]
    listed(groups, args[0] == "pin")
    if args[0] == "pin":
        rule = {"Description": "music-viz (made by music-viz --pin)", "wmclass": "pinned-music", "wmclassmatch": 1,
                "wmclasscomplete": "false", "types": 1, "position": f"{x},{y}", "size": f"{w},{h}", "desktops": ""}
        for k, v in (("above", "false"), ("below", "true"), ("minimize", "false"), ("skippager", "true"),
                     ("skipswitcher", "true"), ("skiptaskbar", "true"), ("acceptfocus", "false"), ("decorationpolicy", "none")):
            rule[k] = v
        for k in ("position", "size", "desktops", "above", "below", "minimize", "skippager", "skipswitcher",
                  "skiptaskbar", "acceptfocus", "decorationpolicy"): rule[k + "rule"] = 2      # 2 = force
        groups.append([f"[{NAME}]", [f"{k}={v}" for k, v in rule.items()]])
    save(groups); reload()
    print("music-viz: pinned to " + args[1] if args[0] == "pin" else "music-viz: unpinned")

main(sys.argv[1:])
