#!/usr/bin/env python3
"""focus-tab.py <source>          -> switches to a browser tab of that source's site (its sites, sources.py: spotify,
                                    soundcloud, youtube, tidal...), and raises its window.
   focus-tab.py --using <source>  -> only tells (exit status 0) whether a browser is playing it, or has it paused: the
                                    one you're using, as the browser's player (or Plasma's) tells it
Exit status 1 if there's none it can switch to. It tries, in this order:
  1. page-volume.user.js, through the relay: tabs that have played something
  2. the browser itself (MPRIS Raise): the tab its media keys control
  3. the Plasma Integration add-on: any tab"""
import json, os, re, subprocess, sys, time, unicodedata, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
RELAY = os.environ.get("MUSICVIZ_RELAY", "http://127.0.0.1:8974")
HOSTS = {"spotify": ["open.spotify.com"], "soundcloud": ["soundcloud.com", "www.soundcloud.com"],
         "youtube": ["www.youtube.com", "music.youtube.com"]}
BROWSER = re.compile(r"(firefox|librewolf|chrom|brave|vivaldi|opera|google-chrome|microsoft-edge|safari)", re.I)

def run(*cmd):
    try: return subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired): return ""

def on(url, hosts):
    m = re.match(r"https?://([A-Za-z0-9.-]+)(?:[/:?#]|$)", url)
    return bool(m) and m.group(1).lower() in hosts

def window(cls, hint):
    """Raises the browser's window: the one with hint in its title, if any."""
    time.sleep(0.3)                                    # until the browser has switched, and the title with it
    subprocess.run([os.path.join(HERE, "focus-app.sh"), cls, "".join(c for c in hint if unicodedata.category(c)[0] != "C")])

def by_page(site, hosts):
    for host in hosts:
        try:
            r = urllib.request.Request(f"{RELAY}/focus?host={host}", headers={"X-Music-Viz": "1"})
            with urllib.request.urlopen(r, timeout=1) as f: cls = f.read().decode()
        except (OSError, ValueError): continue
        if re.fullmatch(r"[a-z]{1,20}", cls): window(cls, site); return True
    return False

def by_player(site, hosts):
    for p in run("playerctl", "-l").split():
        m = BROWSER.match(p)
        if not m or not on(run("playerctl", "-p", p, "metadata", "xesam:url").strip(), hosts): continue
        title = run("playerctl", "-p", p, "metadata", "title").strip()
        if subprocess.run(["busctl", "--user", "call", "org.mpris.MediaPlayer2." + p, "/org/mpris/MediaPlayer2",
                           "org.mpris.MediaPlayer2", "Raise"], capture_output=True, timeout=5).returncode: continue
        window(m.group(1), title or site); return True
    return False

def by_addon(site, hosts):
    for line in run("busctl", "--user", "list", "--no-legend").splitlines():
        name, pid = (line.split() + ["", ""])[:2]
        if not name.startswith("org.kde.plasma.browser_integration"): continue
        call = ("busctl", "--user", "--json=short", "call", name, "/TabsRunner", "org.kde.krunner1")
        try:
            try: tabs = json.loads(run(*call, "Match", "s", site))["data"][0]
            finally: run(*call, "Teardown")            # or it would go on answering with these
            tabs = [t for t in tabs if any(on(u, hosts) for u in t[5].get("urls", {}).get("data", []))]
        except (ValueError, LookupError, TypeError): continue
        if not tabs: continue
        tab = max(tabs, key=lambda t: (t[2].startswith("audio-volume"), t[4]))      # the one making sound, if any
        run(*call, "Run", "ss", tab[0], "")
        parent = run("ps", "-o", "comm=", "-p", run("ps", "-o", "ppid=", "-p", pid).strip() or "0").strip()
        m = BROWSER.match(parent)
        window(m.group(1) if m else "firefox|chrom", tab[1]); return True
    return False

def hosts_of(name):
    """The sites of a source: its .source file's, else the ones above."""
    try:
        sys.path.insert(0, HERE); import sources
        p = sources.path_of(name); s = sources.read(p) if p else None
        if s and s.get("sites"): return [h.lower() for h in s["sites"].split()]
    except Exception: pass
    return HOSTS.get(name) or HOSTS.get(name.removesuffix("-web"))

def using(hosts):
    """Whether a browser's player is on one of these sites, playing or paused (not stopped: a tab that's just open)."""
    for p in run("playerctl", "-l").split():
        if not (BROWSER.match(p) or p == "plasma-browser-integration"): continue
        if run("playerctl", "-p", p, "status").strip() in ("Playing", "Paused") and \
           on(run("playerctl", "-p", p, "metadata", "xesam:url").strip(), hosts): return True
    return False

if __name__ == "__main__":
    args = sys.argv[1:]; ask = args[:1] == ["--using"]; args = args[1:] if ask else args
    hosts = hosts_of(args[0]) if args else None
    if not hosts: sys.exit(__doc__)
    if ask: sys.exit(0 if using(hosts) else 1)
    site = args[0].removesuffix("-web")      # (the word the Plasma add-on's search looks for: spotify, not spotify-web)
    sys.exit(0 if any(f(site, hosts) for f in (by_page, by_player, by_addon)) else 1)
