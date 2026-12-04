#!/usr/bin/env python3
"""Pins the panel on macOS, and pops it out: what ../pin.py does with KWin on Plasma.
A pinned panel is a kitty panel (kitten panel) on the desktop, below other windows and without a titlebar.
  pin.py pin <place> <width> <height>   remember the place (a corner or center), and restart a running panel there
  pin.py unpin                          forget it, and restart a running panel as a normal window
  pin.py panel <width> <height>         for music-viz: the kitten panel options to start with (none: not pinned)
  pin.py toggle                         pops a pinned panel out, or puts it back: popped out, it's an ordinary window
                                        in the middle, to move, resize or make fullscreen (popout.py)
  pin.py full                           pops it out straight into fullscreen
  pin.py under | over                   (nothing: other windows can always go over the popped-out panel)
  pin.py home                           puts it back if it's popped out
  pin.py refocus                        gives the focus back to the app that had it before the panel started
The place is kept in ~/.config/music-viz/pin. Positions are on the main screen (the one with the menu bar),
inside the menu bar and the Dock."""
import json, os, subprocess, sys, time
PLACES = ("top-left", "top-right", "bottom-left", "bottom-right", "center")
HERE = os.path.dirname(os.path.abspath(__file__))
PIN = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "music-viz", "pin")
RUNTIME = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
STATE = os.path.join(RUNTIME, "music-viz-pinned")            # the running panel's settings, from `panel`
POPPED = os.path.join(RUNTIME, "music-viz-panel", "popped")   # for the panel's icon (as on Plasma)

def die(msg): sys.exit("music-viz: " + msg)

def place():
    try: p = open(PIN, encoding="utf-8").read().strip()
    except OSError: return None
    return p if p in PLACES else None

def screen():
    """Name, usable area (x, y from the top left, width and height, in points), and the app in front, from AppKit."""
    js = """ObjC.import("AppKit"); const s = $.NSScreen.screens.objectAtIndex(0), v = s.visibleFrame,
      f = $.NSWorkspace.sharedWorkspace.frontmostApplication;
    JSON.stringify({name: s.localizedName.js, x: v.origin.x, y: s.frame.size.height - v.origin.y - v.size.height,
                    w: v.size.width, h: v.size.height, front: f.isNil() ? 0 : f.processIdentifier})"""
    try: return json.loads(subprocess.run(["osascript", "-l", "JavaScript", "-e", js], capture_output=True, text=True, timeout=10).stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired): die("couldn't read the screen layout")

def settings(where, w, h, sw, sh):
    """kitten panel settings that put a w x h panel at where. center anchors it to all sides of the usable
    area, and the margins shrink it to its corner."""
    w, h = min(w, sw), min(h, sh)
    if where == "center": return {"edge": "center-sized", "columns": f"{w}px", "lines": f"{h}px"}
    x = sw - w if "right" in where else 0; y = sh - h if "bottom" in where else 0
    return {"edge": "center", "margin-left": x, "margin-top": y, "margin-right": sw - w - x, "margin-bottom": sh - h - y}

def panel(w, h):
    where = place()
    if not where:
        try: os.unlink(STATE)
        except OSError: pass
        return
    s = screen(); sw, sh = int(s["w"]), int(s["h"])
    keys = settings(where, w, h, sw, sh)
    with open(STATE, "w", encoding="utf-8") as f: json.dump({"keys": keys, "w": min(w, sw), "h": min(h, sh), "front": s["front"], "name": s["name"]}, f)
    for k, v in {**keys, "layer": "bottom", "focus-policy": "on-demand", "output-name": s["name"]}.items(): print(f"--{k}={v}")

def state():
    try: return json.load(open(STATE, encoding="utf-8"))
    except (OSError, ValueError): return None

def popout(*args):
    """Runs popout.py in the running panel's kitty."""
    to = os.environ.get("KITTY_LISTEN_ON")
    if not to: return False
    try: return subprocess.run(["kitten", "@", "--to", to, "kitten", os.path.join(HERE, "popout.py"), *map(str, args)],
                               capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired): return False

TITLEBAR = 28      # points, above the inside of a popped-out window

def mark(popped):
    try:
        if popped: os.makedirs(os.path.dirname(POPPED), 0o700, exist_ok=True); open(POPPED, "w").close()
        else: os.unlink(POPPED)
    except OSError: pass

def home(s):
    if not os.path.exists(POPPED): return
    keys = {**s["keys"], "layer": "bottom", "focus-policy": "on-demand"}
    if s.get("name"): keys["output-name"] = s["name"]
    popout("home", *(f"{k}={v}" for k, v in keys.items()))
    mark(False)              # (also when the panel is gone)

def toggle(s, *then):
    if os.path.exists(POPPED): return home(s)
    sc, w, h = screen(), s["w"], s["h"]
    x = sc["x"] + (sc["w"] - w) // 2; y = sc["y"] + TITLEBAR + max(0, (sc["h"] - h - TITLEBAR) // 2)
    if popout("out", int(x), int(y), w, h, *then): mark(True)


def refocus(s):
    """kitty's panel takes the focus when it starts; on Plasma, a pinned panel only takes it when it's clicked."""
    if not s.get("front"): return
    time.sleep(0.5)
    js = f'ObjC.import("AppKit"); const a = $.NSRunningApplication.runningApplicationWithProcessIdentifier({int(s["front"])}); a.isNil() || a.activateWithOptions(0)'
    subprocess.run(["osascript", "-l", "JavaScript", "-e", js], capture_output=True, timeout=10)

def restart():
    """Starts a running panel again, so that it's pinned or unpinned now."""
    for f in os.listdir(RUNTIME) if os.path.isdir(RUNTIME) else []:
        if not f.startswith("music-viz-kitty-") or not f[16:].isdigit(): continue
        shell = int(f[16:])                       # music-viz, which waits for kitty
        try: os.kill(shell, 0); kitty = int(open(os.path.join(RUNTIME, "music-viz-panel", "kitty")).read())
        except (OSError, ValueError): continue
        try: os.kill(kitty, 15)
        except OSError: continue
        for _ in range(50):
            try: os.kill(shell, 0); time.sleep(0.1)
            except OSError: break
        print("music-viz: starting the panel again")
        subprocess.run([os.path.join(HERE, "music-viz")], stdin=subprocess.DEVNULL)
        return

def main(args):
    cmd = args[0] if args else ""
    if cmd == "panel": return panel(int(args[1]), int(args[2]))
    if cmd in ("pin", "unpin"):
        if cmd == "unpin":
            if not place(): die("not pinned")
            os.unlink(PIN)
        else:
            if len(args) < 2 or args[1] not in PLACES: die("choose a place: " + ", ".join(PLACES))
            os.makedirs(os.path.dirname(PIN), exist_ok=True)
            with open(PIN, "w", encoding="utf-8") as f: f.write(args[1] + "\n")
        print("music-viz: pinned to " + args[1] if cmd == "pin" else "music-viz: unpinned")
        return restart()
    s = state()
    if not s or not place(): return                   # not running pinned: nothing to pop out
    if cmd == "toggle": toggle(s)
    elif cmd == "full": toggle(s, "full")      # popped out and straight to fullscreen (tabguard.py's button)
    elif cmd == "home": home(s)
    elif cmd == "refocus": refocus(s)

main(sys.argv[1:])
