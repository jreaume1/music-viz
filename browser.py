#!/usr/bin/env python3
"""The browser the panel's buttons use: the one in your config (browser = firefox, chrome, ...), or with
browser = default (or auto, its old name) your system's default browser. Zen and other Firefox-based browsers open pages in a new tab.
  browser.py which                 prints  key, name, icon and the player name it has in the panel, a tab between each
  browser.py open [<page>]         opens it (the page in a new tab) and brings it to the front
  browser.py focus [<hint>]        brings it to the front: on Linux, its window with the hint in its title if there is one
  browser.py list                  prints the browsers this computer has, key and name with a tab between, the system's
                                   default first (for the settings)"""
import os, plistlib, re, shutil, subprocess, sys, time
HERE = os.path.dirname(os.path.realpath(__file__))
MAC = sys.platform == "darwin"
GLOBE = ""
# key: name, icon, Linux commands (flatpak:<id>: a Flatpak), Linux process, KWin window class, macOS bundle id,
# player name (Linux, macOS)
KNOWN = {
    "firefox":   ("Firefox",   "", ["firefox"], "firefox", "firefox", "org.mozilla.firefox", "firefox", "firefox"),
    "librewolf": ("LibreWolf", GLOBE, ["librewolf"], "librewolf", "librewolf", "io.gitlab.librewolf-community", "librewolf", "librewolf"),
    "zen":       ("Zen",       GLOBE, ["zen-browser", "zen", "zen-bin", "/opt/zen-browser-bin/zen-bin", "flatpak:app.zen_browser.zen"],
                  "zen|zen-bin", "zen", "app.zen-browser.zen", "zen", "zen"),
    "chrome":    ("Chrome",    "", ["google-chrome-stable", "google-chrome"], "chrome", "google-chrome", "com.google.Chrome", "chromium", "google-chrome"),
    "chromium":  ("Chromium",  "", ["chromium", "chromium-browser"], "chromium", "chromium", "org.chromium.Chromium", "chromium", "chromium"),
    "brave":     ("Brave",     GLOBE, ["brave", "brave-browser"], "brave", "brave", "com.brave.Browser", "brave", "brave"),
    "edge":      ("Edge",      "", ["microsoft-edge-stable", "microsoft-edge"], "msedge", "microsoft-edge", "com.microsoft.edgemac", "chromium", "microsoft-edge"),
    "vivaldi":   ("Vivaldi",   GLOBE, ["vivaldi-stable", "vivaldi"], "vivaldi-bin", "vivaldi", "com.vivaldi.Vivaldi", "chromium", "vivaldi"),
    "opera":     ("Opera",     "", ["opera"], "opera", "opera", "com.operasoftware.Opera", "chromium", "opera"),
    "safari":    ("Safari",    "", [], "", "", "com.apple.Safari", "", "safari"),
    "arc":       ("Arc",       GLOBE, [], "", "", "company.thebrowser.Browser", "", "chromium.arc"),
}
QUIET = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def key_of(name):
    """The key for a .desktop file name or a bundle id, or ""."""
    name = name.lower()
    for k, v in KNOWN.items():
        if v[5].lower() == name: return k
    if re.match(r"(app\.)?zen([-_.]|$)", name): return "zen"           # zen.desktop, zen-alpha.desktop, app.zen_browser.zen.desktop
    for k in ("librewolf", "firefox", "chromium", "chrome", "brave", "edge", "vivaldi", "opera", "safari", "arc"):
        if k in name: return k
    return ""

def default():
    """The system's default browser."""
    if MAC:
        try:
            with open(os.path.expanduser("~/Library/Preferences/com.apple.LaunchServices/com.apple.launchservices.secure.plist"), "rb") as f:
                handlers = plistlib.load(f).get("LSHandlers", [])
        except (OSError, ValueError, plistlib.InvalidFileException): handlers = []
        for scheme in ("https", "http"):
            for h in handlers:
                if h.get("LSHandlerURLScheme") == scheme and key_of(h.get("LSHandlerRoleAll", "")): return key_of(h["LSHandlerRoleAll"])
        return "safari"                                    # (what a Mac starts with)
    try: k = key_of(subprocess.run(["xdg-settings", "get", "default-web-browser"], capture_output=True, text=True, timeout=5).stdout.strip())
    except (OSError, subprocess.TimeoutExpired): k = ""
    if k: return k
    return next((k for k, v in KNOWN.items() if any(command(c) for c in v[2])), "firefox")      # the first one installed

def command(c):
    """How to start c: [path], ["flatpak", "run", id] if that Flatpak is installed, or None."""
    if c.startswith("flatpak:"):
        if not shutil.which("flatpak"): return None
        return ["flatpak", "run", c[8:]] if subprocess.run(["flatpak", "info", c[8:]], **QUIET).returncode == 0 else None
    path = shutil.which(c)
    return [path] if path else None

def installed(k):
    """Whether this computer has browser k."""
    if MAC:
        if not KNOWN[k][5]: return False
        try: return bool(subprocess.run(["mdfind", f"kMDItemCFBundleIdentifier == '{KNOWN[k][5]}'"], capture_output=True,
                                        text=True, timeout=5).stdout.strip())
        except (OSError, subprocess.TimeoutExpired): return False
    return any(command(c) for c in KNOWN[k][2])

def chosen():
    want = (os.environ.get("MUSICVIZ_BROWSER") or "default").lower()
    return want if want in KNOWN else default()

def focus(k, hint=""):
    if MAC: subprocess.run(["open", "-b", KNOWN[k][5]], **QUIET); return
    if KNOWN[k][4]: subprocess.run([os.path.join(HERE, "focus-app.sh"), KNOWN[k][4], hint], **QUIET)

def open_(k, page=""):
    name, _, commands, proc, *_ = KNOWN[k]
    if MAC:                                                 # open brings it to the front too
        if subprocess.run(["open", "-b", KNOWN[k][5]] + ([page] if page else []), **QUIET).returncode and page:
            subprocess.run(["open", page], **QUIET)         # not installed: the default browser
        return
    start = next((command(c) for c in commands if command(c)), None)
    if not start:                                         # not installed (or not one for Linux): the default browser
        if page: subprocess.Popen(["xdg-open", page], start_new_session=True, **QUIET)
        return
    running = bool(proc) and subprocess.run(["pgrep", "-x", proc], **QUIET).returncode == 0
    if page: args = start + (["--new-tab", page] if k in ("firefox", "librewolf", "zen") else [page])
    elif running: return focus(k)
    else: args = start
    subprocess.Popen(args, start_new_session=True, **QUIET)
    time.sleep(0.8); focus(k)

def main(args):
    k = chosen(); what = args[0] if args else "which"
    if what == "which": print("\t".join((k, KNOWN[k][0], KNOWN[k][1], KNOWN[k][7 if MAC else 6] or k)))
    elif what == "open":
        page = args[1] if len(args) > 1 else ""
        if page and not re.match(r"https://[A-Za-z0-9.-]+/", page): sys.exit("browser.py: only https pages")
        open_(k, page)
    elif what == "focus": focus(k, args[1] if len(args) > 1 else "")
    elif what == "list":
        d = default()
        for b in [d] + [b for b in KNOWN if b != d and installed(b)]: print(f"{b}\t{KNOWN[b][0]}")
    else: sys.exit(__doc__)

if __name__ == "__main__": main(sys.argv[1:])
