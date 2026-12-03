#!/usr/bin/env python3
"""Knows what plays on a Mac, which has no MPRIS. The commands in bin/ that stand in for playerctl, busctl, gdbus and pactl
read that, and pass commands on, in $XDG_RUNTIME_DIR:
  players/<name>      what that player does, a line for each of FIELDS
  events/<name>       what it did, as gdbus would say it
  sink-inputs.json    the players, as pactl would list them; streams/<number> has the app of one (its bundle id)
  players.ctl         takes commands: "<command> <name> [<number>]"
Spotify and Music are asked with AppleScript, through helper.m, which also tells when they do something. Everything else is
what macOS itself says plays now, which is one app at a time (media-control)."""
import base64, fcntl, hashlib, json, os, queue, re, subprocess, sys, threading, time, traceback, unicodedata, urllib.parse, urllib.request
RUN = os.environ["XDG_RUNTIME_DIR"]
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "music-viz")
HELPER, RELAY = os.environ.get("MUSICVIZ_HELPER", ""), os.environ.get("MUSICVIZ_RELAY", "http://127.0.0.1:8974")
SPOTIFY, MUSIC = "com.spotify.client", "com.apple.Music"
NAMES = ((SPOTIFY, "spotify"), (MUSIC, "music"), ("org.mozilla.firefox", "firefox"), ("org.mozilla.nightly", "firefox"),
         ("com.google.Chrome", "google-chrome"), ("org.chromium.Chromium", "chromium"), ("com.brave.Browser", "brave"),
         ("com.microsoft.edgemac", "microsoft-edge"), ("com.vivaldi.Vivaldi", "vivaldi"), ("com.operasoftware.Opera", "opera"),
         ("company.thebrowser.Browser", "chromium.arc"), ("com.apple.Safari", "safari"))
CHROMES = ("google-chrome", "chromium", "chromium.arc", "brave", "microsoft-edge", "vivaldi", "opera")
FIELDS = ("status", "title", "artist", "album", "art", "url", "track", "length", "pos", "at", "rate", "volume", "can", "app")
BLANK = dict(status="Paused", title="", artist="", album="", art="", url="", track="", length=0, pos=None, at=0, rate=1000,
             volume="", can="true true true true true", app="")      # times in µs; rate: 1000 is normal; can: previous next seek pause play
HOLD = 0.8                    # seconds a command of ours is believed over what the player says
ASK = {SPOTIFY: '''set d to character id 31
tell application id "com.spotify.client"
	set s to player state as text
	if s is "stopped" then return s
	set t to current track
	return s & d & (name of t) & d & (artist of t) & d & (album of t) & d & (duration of t) & d & (player position) & d & (sound volume) & d & (artwork url of t) & d & (spotify url of t)
end tell''', MUSIC: '''set d to character id 31
tell application id "com.apple.Music"
	set s to player state as text
	if s is "stopped" then return s
	set p to player position
	set v to sound volume
	set t to current track
	return s & d & (name of t) & d & (artist of t) & d & (album of t) & d & (duration of t) & d & p & d & v & d & "" & d & (database ID of t)
end tell'''}
DO = {"play": "play", "pause": "pause", "play-pause": "playpause", "next": "next track", "previous": "previous track"}
SEND = {"play": "play", "pause": "pause", "play-pause": "toggle-play-pause", "next": "next-track", "previous": "previous-track"}
QUIET = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

lock, kick, todo = threading.RLock(), threading.Event(), queue.Queue()
players, numbers, held, pages, since = {}, {}, {}, {}, {}
asked, media, current, current_app = set(), {}, "", ""      # apps that answer AppleScript; what macOS says plays now, and whose it is

def us(): return int(time.time() * 1e6)
def clean(v): return "".join(c for c in str(v or "") if unicodedata.category(c)[0] != "C").strip()
def number(t):                # AppleScript writes them as the language does
    try: return float(t.replace(",", "."))
    except ValueError: return 0.0

def name_of(app):
    return next((n for a, n in NAMES if app.startswith(a)), "") or re.sub(r"[^a-z0-9_-]", "", app.rpartition(".")[2].lower()) or "player"

def put(path, text):
    tmp = os.path.join(RUN, f".tmp{threading.get_ident()}")
    with open(tmp, "w", encoding="utf-8") as f: f.write(text)
    os.replace(tmp, os.path.join(RUN, path))

def where(s, t):
    """How far player s is at the time t. None: it doesn't tell."""
    if s["pos"] is None: return None
    p = s["pos"] + ((t - s["at"]) * s["rate"] // 1000 if s["status"] == "Playing" else 0)
    return max(0, min(p, s["length"]) if s["length"] else p)

def listing():
    items = []
    for name, s in players.items():
        n = numbers.setdefault(s["app"], len(numbers) + 1); put(f"streams/{n}", s["app"] + "\n")
        items.append({"index": n, "corked": s["status"] != "Playing", "mute": False, "volume": {"front-left": {"value": 65536}},
                      "properties": {"application.name": name, "media.name": s["title"]}})
    put("sink-inputs.json", json.dumps(items))

def tell(name, **new):
    """Player name is like that now: writes it down, and what it did."""
    with lock:
        old = players.get(name); s = {**BLANK, **(old or {}), **new}; said = []
        if old and s["title"] == old["title"] and None not in (s["pos"], old["pos"]):
            off = s["pos"] - where(old, s["at"])
            if abs(off) > 1500000: said.append(f"org.mpris.MediaPlayer2.Player.Seeked (int64 {s['pos']},)")
            elif abs(off) < 200000 and (s["status"], s["rate"]) == (old["status"], old["rate"]): s["pos"], s["at"] = old["pos"], old["at"]      # as good
        if s == old: return
        players[name] = s
        if not old or s["status"] != old["status"]:
            said.append(f"org.freedesktop.DBus.Properties.PropertiesChanged ('org.mpris.MediaPlayer2.Player', {{'PlaybackStatus': <'{s['status']}'>}}, @as [])")
        put("players/" + name, "".join(("" if s[k] is None or k == "length" and not s[k] else str(s[k])) + "\n" for k in FIELDS))
        if not old or any(s[k] != old[k] for k in ("status", "title", "app")): listing()
        if said:
            with open(os.path.join(RUN, "events", name), "a", encoding="utf-8") as f: f.writelines(f"/org/mpris/MediaPlayer2: {l}\n" for l in said)

def drop(name):
    with lock:
        if players.pop(name, None) is None: return
        os.unlink(os.path.join(RUN, "players", name)); listing()

class Scripts:
    """Runs AppleScripts in helper.m, or with osascript if that isn't built."""
    def __init__(self): self.p, self.n, self.answers, self.cond = None, 0, {}, threading.Condition()
    def run(self):
        if not os.access(HELPER, os.X_OK): time.sleep(60); return
        p = subprocess.Popen([HELPER, "watch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8", errors="replace")
        with self.cond: self.p = p
        for line in p.stdout:
            k, _, rest = line.rstrip("\n").partition("\t")
            if k == "changed": kick.set(); continue
            with self.cond: self.answers[k] = rest; self.cond.notify_all()
        with self.cond: self.p = None; self.answers.clear(); self.cond.notify_all()
        p.wait()
    def ask(self, app, source):
        """("ok", what it answered), ("off", "") if the app isn't running, ("no", why) if it can't be asked."""
        with self.cond:
            p = self.p
            if p:
                self.n += 1; k = str(self.n)
                try: p.stdin.write(f"{k}\t{app}\t{base64.b64encode(source.encode()).decode()}\n"); p.stdin.flush()
                except OSError: return "no", ""
                self.cond.wait_for(lambda: k in self.answers or self.p is not p, 120)      # (the first time, macOS asks the user)
                how, _, text = self.answers.pop(k, "no").partition("\t")
                if how != "ok": return how, text
                try: return "ok", base64.b64decode(text).decode("utf-8", "replace")
                except ValueError: return "no", ""
        if app not in ASK: return "no", ""
        if subprocess.run(["pgrep", "-x", "Spotify" if app == SPOTIFY else "Music"], **QUIET).returncode: return "off", ""
        r = subprocess.run(["osascript", "-e", source], stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
        return ("no", "") if r.returncode else ("ok", r.stdout.decode("utf-8", "replace").rstrip("\n"))
scripts = Scripts()

def poll(app):
    """Asks Spotify or Music what it does."""
    name = name_of(app); how, text = scripts.ask(app, ASK[app]); t = us(); f = text.split("\x1f")
    with lock:
        if how != "ok" or len(f) < 9 and f[0] not in ("stopped", "kPSS"):      # off, or not allowed: what macOS says, then
            asked.discard(app)
            if current_app == app: on_media()
            else: drop(name)
            return
        asked.add(app)
        if len(f) < 9 or not clean(f[1]): return drop(name)
        if time.monotonic() < held.get(name, 0): return
        v = ["" if x == "missing value" else clean(x) for x in f]; m = re.fullmatch(r"spotify:(track|episode|ad):([A-Za-z0-9]+)", v[8])
        tell(name, app=app, status="Playing" if v[0] in ("playing", "kPSP", "fast forwarding", "rewinding") else "Paused", title=v[1], artist=v[2], album=v[3],
             length=int(number(v[4]) * (1e3 if app == SPOTIFY else 1e6)), pos=int(number(v[5]) * 1e6), at=t, rate=1000, volume=f"{number(v[6]) / 100:.2f}",
             art=v[7] if v[7].startswith("https://") else media.get("_art", "") if app == current_app and clean(media.get("title")) == v[1] else "",
             url=f"https://open.spotify.com/{m[1]}/{m[2]}" if m else "", track=v[8], can=BLANK["can"])

# --- what macOS says plays now
def cover(data):
    """Keeps a cover, for make-record.sh."""
    try: raw = base64.b64decode(data)
    except ValueError: return ""
    f = os.path.join(CACHE, "art", hashlib.sha1(raw).hexdigest()[:16])
    if raw and not os.path.exists(f):
        with open(f + ".new", "wb") as o: o.write(raw)
        os.replace(f + ".new", f)
    return "file://" + f if raw else ""

def stream():
    global media
    try: p = subprocess.Popen(["media-control", "stream", "--micros"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, encoding="utf-8", errors="replace")
    except OSError as e: print("media-control:", e, file=sys.stderr, flush=True); time.sleep(60); return
    for line in p.stdout:
        try: m = json.loads(line); new = m.get("payload") or {}
        except (ValueError, AttributeError): continue
        with lock:
            if not m.get("diff"): media = {}
            for k, v in new.items():
                if k == "artworkData": k, v = "_art", cover(v) if v else None      # (big)
                if v is None: media.pop(k, None)
                else: media[k] = v
            try: on_media()
            except Exception: traceback.print_exc(); sys.stderr.flush()
    p.wait()

def on_media():
    global current, current_app
    with lock:
        m = media; app = str(m.get("parentApplicationBundleIdentifier") or m.get("bundleIdentifier") or ""); title = clean(m.get("title"))
        if not re.fullmatch(r"[A-Za-z0-9.-]+", app) or not title: app = ""
        name = name_of(app) if app and app not in asked else ""
        if current and current != name and current_app not in asked: drop(current)
        current, current_app = name, app
        if not name: return kick.set()
        if time.monotonic() < held.get(name, 0): return                           # (again soon: see main)
        playing, t = bool(m.get("playing")), us(); rate = m.get("playbackRate") or 1
        length, pos, at = (m.get(k) for k in ("durationMicros", "elapsedTimeMicros", "timestampEpochMicros"))
        cmds = [c for c in m.get("supportedCommands") or [] if isinstance(c, dict)]
        can = lambda *ids: "true" if not cmds or any(c.get("id") in ids and c.get("enabled", True) for c in cmds) else "false"
        url = pages[name][1] if pages.get(name, ("",))[0] == title else ""
        skips = lambda *ids: "true" if sc_skips and soundcloud(url) else can(*ids)      # (SoundCloud's own buttons, by Safari's script)
        tell(name, app=app, status="Playing" if playing else "Paused", title=title, artist=clean(m.get("artist")), album=clean(m.get("album")), art=m.get("_art", ""),
             url=url, track="", length=int(length) if length and 0 < length < 4e11 else 0,
             pos=None if pos is None else max(0, int(pos)), at=int(at) if at and playing else t, rate=int(rate * 1000) if playing and rate > 0 else 1000,
             volume="", can=" ".join((skips(5), skips(4), "true", can(1, 2), can(0, 2))))

sc_browser = ("", "")         # the browser that last played SoundCloud: (name, app)
sc_skips = False              # whether the SoundCloud page playing presses next and previous itself (Safari's script)
def soundcloud(url): return (urllib.parse.urlparse(url or "").hostname or "").endswith("soundcloud.com")
def adverts():
    """SoundCloud's ads: macOS says nothing plays meanwhile (Safari), but soundcloud-nav.user.js tells the relay. The
    browser shows them then, as an ad from SoundCloud (nowplaying.sh asks the relay too, and says so)."""
    global sc_browser, sc_skips
    with lock: url = players.get(current, BLANK)["url"] if current else ""
    skips = soundcloud(url) and relay("/skip?host=soundcloud.com") == "ok"
    with lock:
        if skips != sc_skips: sc_skips = skips; on_media()
        for n, s in players.items():
            if s["track"] != "ad" and (urllib.parse.urlparse(s["url"]).hostname or "").endswith("soundcloud.com"): sc_browser = (n, s["app"])
        name, app = sc_browser; fake = players.get(name, BLANK)["track"] == "ad"
        if not name or current and not fake: return                              # (something plays, and says so itself)
    ad = relay("/ad?ch=sc") == "1"
    with lock:
        if ad and not current:
            tell(name, app=app, status="Playing", title="Advertisement", artist="Sponsored", album="", art="", url="https://soundcloud.com/",
                 track="ad", length=0, pos=None, volume="", can="false false false true true")
        elif not ad and fake: drop(name)

def relay(path):
    try:
        r = urllib.request.Request(RELAY + path, headers={"X-Music-Viz": "1"})
        with urllib.request.urlopen(r, timeout=0.5) as f: return f.read().decode("utf-8", "replace")
    except (OSError, ValueError): return ""

def browse():
    """Which page a browser plays from: its userscript knows (spotify-nav-server.py), or the browser's tab of that title."""
    with lock: name, app, title = current, current_app, players.get(current, BLANK)["title"]
    if not title or not (name in ("firefox", "safari") or name in CHROMES): return
    if since.get(name, ("",))[0] != title: since[name] = (title, time.monotonic())
    known = pages.get(name, ("", ""))[1] if pages.get(name, ("",))[0] == title else ""
    young = time.monotonic() - since[name][1] < 6                                # (the page may still tell of the last one)
    if known and not young: return
    url, _, family = relay("/playing").partition("\n")
    if family != ("firefox" if name == "firefox" else "chrom" if name in CHROMES else ""): url = ""
    if not url and not known and young and name != "firefox" and len(since[name]) == 2:
        since[name] += (True,)                                                   # (asked once for each title)
        q, what = title.replace("\\", "\\\\").replace('"', '\\"'), "name" if name == "safari" else "title"
        url = scripts.ask(app, f'tell application id "{app}"\n\trepeat with w in windows\n\t\trepeat with t in tabs of w\n'
                               f'\t\t\tif ({what} of t) contains "{q}" then return URL of t\n\t\tend repeat\n\tend repeat\nend tell\nreturn ""')[1]
    if re.fullmatch(r"https?://[!-~]{1,2000}", url) and url != known:
        pages[name] = (title, url)
        with lock:
            if current == name and players.get(name, BLANK)["title"] == title: tell(name, url=url)

# --- commands
def obey(line):
    m = re.fullmatch(r"([a-z-]+) ([A-Za-z0-9._-]+)(?: ([0-9]+(?:\.[0-9]+)?))?", line.strip())
    if not m: return
    cmd, name, n = m[1], m[2], float(m[3] or 0)
    playing = None            # play-pause of what macOS says plays: whether it does right now (what it said last can be old)
    if cmd == "play-pause" and name == current and current_app not in asked:
        try: playing = bool(json.loads(subprocess.run(["media-control", "get"], capture_output=True, text=True, timeout=3).stdout or "{}").get("playing"))
        except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired): pass
    with lock:
        s = players.get(name); t = us()
        if not s: return
        app = s["app"]; scripted = app in asked
        if not scripted and (name != current or cmd == "volume"): return         # (macOS only takes commands for what plays now)
        if cmd in ("play", "pause", "play-pause"):
            on = cmd == "play" or cmd == "play-pause" and not (s["status"] == "Playing" if playing is None else playing)
            held[name] = time.monotonic() + HOLD; tell(name, status="Playing" if on else "Paused", pos=where(s, t), at=t)
        elif cmd == "position": held[name] = time.monotonic() + HOLD; tell(name, pos=int(n * 1e6), at=t)
        elif cmd == "volume": held[name] = time.monotonic() + HOLD; tell(name, volume=f"{min(1.0, n):.2f}")
    if cmd == "raise":
        host = urllib.parse.urlparse(s["url"]).hostname or ""
        if host and app not in ASK: relay("/focus?host=" + urllib.parse.quote(host))
        subprocess.run(["open", "-b", app], **QUIET); return
    if scripted:
        do = {"position": f"set player position to ({int(n * 1000)} / 1000)", "volume": f"set sound volume to {round(min(1.0, n) * 100)}"}.get(cmd) or DO.get(cmd)
        if do: scripts.ask(app, f'tell application id "{app}" to {do}')
    else:
        do = ["seek", f"{n:.3f}"] if cmd == "position" else [SEND[cmd]] if cmd in SEND else None
        if cmd == "play-pause": do = ["play" if on else "pause"]      # Safari's pages take play and pause, but not toggling
        # SoundCloud in Safari: its own buttons, in the page that plays (macOS doesn't always have them)
        if cmd in ("next", "previous") and soundcloud(s["url"]) and relay(f"/skip?host=soundcloud.com&cmd={cmd}") == "ok": do = None
        # a page that seeks itself (SoundCloud in Safari): seeking its audio from here would go behind the site's player
        if cmd == "position" and (name in ("firefox", "safari") or name in CHROMES):
            host = urllib.parse.quote(urllib.parse.urlparse(s["url"]).hostname or "")
            if host and relay(f"/seek?host={host}&ms={int(n * 1000)}&len={s['length'] // 1000}") == "ok": do = None
        if do: subprocess.run(["media-control", *do], timeout=10, **QUIET)
    if cmd in ("next", "previous"): kick.set()

def take():
    path, buf = os.path.join(RUN, "players.ctl"), b""
    if os.path.exists(path): os.unlink(path)
    os.mkfifo(path, 0o600); fd = os.open(path, os.O_RDWR)                        # (both, so that it never ends)
    while True:
        *lines, buf = (buf + os.read(fd, 4096)).split(b"\n")
        for l in lines: todo.put(l.decode("utf-8", "replace"))

def forever(f):
    def loop():
        while True:
            try: f()
            except Exception: traceback.print_exc(); sys.stderr.flush()
            time.sleep(1)
    threading.Thread(target=loop, daemon=True).start()

def work():
    while True:
        line = todo.get()
        try: obey(line)
        except Exception: traceback.print_exc(); sys.stderr.flush()

def main():
    one = open(os.path.join(RUN, "players.lock"), "a")
    try: fcntl.flock(one, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError: return                                                       # another panel's is running
    for d in ("players", "events", "streams"):
        os.makedirs(os.path.join(RUN, d), mode=0o700, exist_ok=True)
        for f in os.listdir(os.path.join(RUN, d)): os.unlink(os.path.join(RUN, d, f))
    art = os.path.join(CACHE, "art"); os.makedirs(art, exist_ok=True)
    for f in os.listdir(art):                                                    # (a record is made of them once)
        if time.time() - os.path.getmtime(os.path.join(art, f)) > 7 * 86400: os.unlink(os.path.join(art, f))
    listing()
    for f in (scripts.run, stream, take, work): forever(f)
    parent = os.getppid(); time.sleep(0.3)
    while os.getppid() == parent:
        kick.wait(1); kick.clear()
        for f in (lambda: poll(SPOTIFY), lambda: poll(MUSIC), browse, adverts):
            try: f()
            except Exception: traceback.print_exc(); sys.stderr.flush()
        for name in [n for n, end in held.items() if time.monotonic() >= end]:   # what was kept back after a command
            held.pop(name, None)
            if name == current: on_media()

if __name__ == "__main__": main()
