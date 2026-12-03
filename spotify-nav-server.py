#!/usr/bin/env python3
"""Tiny localhost relay between the music panel and in-app helpers.
  Spotify  (Spicetify extension musicviz-nav.js):  /push?path=/artist/ID   -> /pop
  /ctx?path=&name=  the extension says which playlist is playing (only taken from the Spotify app)
  /playlist     -> its page and name, one per line. Needs an X-Music-Viz header, like /setvol
  SoundCloud (userscript music-viz.user.js):  /push?ch=sc&cmd=track   -> /pop?ch=sc
  /alive?ch=sc  -> "1" if the SoundCloud userscript polled in the last 3 s
  /ad?ch=sc     -> "1" while the userscript reports an ad is playing
  Volume of web pages (userscript music-viz.user.js):
  /page?id=&host=&top=&vol=&muted=&playing=&t=&d=&v=  a page reports in; the reply is "vol:NN" if it should change
                (t, d, v: the position and length in ms, and YouTube's video id or SoundCloud's track path, if it knows them)
  /want?id=     -> like the reply of /page, but waits for a change (pages pass w=0 to /page then)
  /vol?host=    -> "<percent> <muted>" of the page on that host: the playing one, else the last to play
  /at?host=     -> "<position> <length> <video id or SoundCloud track path>" of that page, in ms. Needs an X-Music-Viz header, like /setvol
  /playing      -> address of the page that's playing, and its browser. Needs the header too
  /setvol?host=&pct=  asks that page to change its volume. Needs an X-Music-Viz header: other
                websites can't send one here, so only the panel can change the volume
  /seek?host=&ms=&len=  asks that page to seek to ms of len, in ms (needs the header too), if it said it can (s=1
                in /page: Safari's script, which seeks with the site's own bar). The reply is "ok" if it was asked
  /skip?host=&cmd=next|previous  the same for the next or previous song (no cmd: "ok" if it can)
  /focus?host=  asks that page to bring its tab to the front (needs the header too); the reply is its browser,
                or nothing if there's no such page or its script is too old to do it
  /src?id=&from=&fname=  that page says which playlist it plays from: path of the set (SoundCloud) or list id
                (YouTube), and its name if known. Needs an X-Music-Viz header, like /setvol
  /from?host=   -> those two, one per line, for the page /vol would take. Needs the header too
  /music-viz.user.js  -> the userscript (Violentmonkey installs it); the addresses of the two it replaced give it too
  /safari/music-viz.user.js  -> the same for Safari's Userscripts (macOS); also at the two old Safari addresses
  /musicviz-nav.js    -> the Spotify extension (Spicetify), to download into Spicetify's Extensions folder
  /help, /help/spotify -> what they add and how to install them (the panel's hints open these)"""
import os, re, sys, threading, time, unicodedata, http.server, urllib.parse
HERE = os.path.dirname(os.path.abspath(__file__))
OK = {"": re.compile(r'^/((track|album|artist|playlist)/[A-Za-z0-9]{10,40}|collection/tracks)$'),
      "sc": re.compile(r'^(track|artist|go:/(?!/)[A-Za-z0-9_./:-]{1,200})$')}        # not //: that would be another site
ID, HOST, PCT = re.compile(r'[a-z0-9]{1,20}'), re.compile(r'[A-Za-z0-9.-]{1,100}'), re.compile(r'100|[0-9]{1,2}')
MS, VIDEO = re.compile(r'[0-9]{1,9}'), re.compile(r'[A-Za-z0-9_-]{11}|/[A-Za-z0-9_-]{1,100}/[A-Za-z0-9_-]{1,200}')      # YouTube's video id; SoundCloud's track path
FROM = re.compile(r'/[A-Za-z0-9_-]{1,80}/sets/[A-Za-z0-9_-]{1,120}(/s-[A-Za-z0-9]{1,40})?|/discover/sets/[A-Za-z0-9_:.-]{1,120}|[A-Za-z0-9_-]{2,64}')
PLAYLIST = re.compile(r'/(playlist/[A-Za-z0-9]{10,40}|collection/tracks)')
SPOTIFY = 'https://xpui.app.spotify.com'        # browsers set Origin themselves: no website can pretend to be it
pending, seen, ad_seen = {}, {}, {}
playing_from = ('', '', 0)                     # page, name, when reported
pages, lock = {}, threading.Condition()        # page id -> what its volume userscript last said

def clean(name):
    """A name fit to be shown in a terminal."""
    return "".join(c for c in name if unicodedata.category(c)[0] != "C")[:120].strip()

def source(q):
    """A page says which playlist it plays from."""
    one = lambda k: q.get(k, [""])[0]
    with lock:
        p = pages.get(one("id"))
        if p: p.update(source=one("from") if FROM.fullmatch(one("from")) else "", name=clean(one("fname")))

def getfrom(host):
    with lock:
        p = find(host)
        return f'{p.get("source", "")}\n{p.get("name", "")}' if p else ""

def focus(host):
    with lock:
        p = find(host) if host else None
        if not p or p["top"] or not p["focus"]: return ""      # (embedded in another site: not its tab)
        p["want"] = "focus"; lock.notify_all()
        return p["focus"]

def report(q, agent=""):
    """A page reports its volume; returns the change it should make, if any."""
    one = lambda k: q.get(k, [""])[0]
    pid, host, vol, now = one("id"), one("host"), one("vol"), time.time()
    if not (ID.fullmatch(pid) and HOST.fullmatch(host) and PCT.fullmatch(vol)): return ""
    with lock:
        for k in [k for k, p in pages.items() if now - p["seen"] > 60]: del pages[k]
        p = pages.setdefault(pid, {"playing": False, "when": 0, "want": "", "hold": 0})
        if one("playing") == "1" or p["playing"]:          # when: start of playing, or when it stopped
            if one("playing") != "1" or not p["playing"]: p["when"] = now
        can = one("f") == "1" and re.search(r"Firefox|Chrome", agent)
        p["focus"] = {"Firefox": "firefox", "Chrome": "chrom"}[can.group()] if can else ""
        p.update(host=host, top=one("top"), seen=now, playing=one("playing") == "1", seeks=one("s") == "1")
        p["at"] = (int(one("t")), int(one("d")), one("v"), now) if MS.fullmatch(one("t")) and MS.fullmatch(one("d")) and VIDEO.fullmatch(one("v")) else None
        if now > p["hold"]: p.update(vol=int(vol), muted=int(one("muted") == "1"))
        return "" if one("w") == "0" else take(p)

def take(p):
    want, p["want"] = p["want"], ""
    return want

def wait_want(pid):
    """Holds the request of the page that volume changes go to, so it gets them right away."""
    end = time.time() + 4
    with lock:
        while True:
            p = pages.get(pid)
            if not p or find(p["host"]) is not p: return ""
            if p["want"] or time.time() >= end: return take(p)
            lock.wait(min(1, max(0.01, end - time.time())))

def find(host):
    """The page reporting from that host (no host: from anywhere, if playing). Of several: the one
    playing (audibly, then the latest to start), else the last one that was."""
    fresh = [p for p in pages.values() if time.time() - p["seen"] < 3.5]
    hits = [p for p in fresh if host in (p["host"], p["top"])] if host else [p for p in fresh if p["playing"]]
    return max(hits, key=lambda p: (p["playing"], p["playing"] and p["vol"] > 0 and not p["muted"], p["when"]), default=None)

def getvol(host):
    with lock:
        p = find(host)
        return f'{p["vol"]} {p["muted"]}' if p else ""

def getat(host):
    with lock:
        p = find(host)
        if not p or not p["at"]: return ""
        t, d, v, when = p["at"]
        if p["playing"]: t += int((time.time() - when) * 1000)      # on from when it said so
        return f"{min(t, d)} {d} {v}"

def getplaying():
    with lock:
        p = find("")
        if not p or p["top"]: return ""                # (embedded in another site)
        return f'https://{p["host"]}/{"watch?v=" + p["at"][2] if p["at"] else ""}\n{p["focus"]}'

def seek(host, ms, length):
    """Asks the page from that host to seek itself to ms of length ms, if it can (Safari's script, macOS): "ok" if it was asked."""
    with lock:
        p = find(host) if MS.fullmatch(ms) and MS.fullmatch(length or "0") else None
        if not p or not p.get("seeks"): return ""
        p["want"] = f"seek:{ms}:{length or 0}"; lock.notify_all()
        return "ok"

def skip(host, cmd):
    """Asks the page from that host to go to the next or previous song itself, if it can (as for seek). No cmd: whether it can."""
    with lock:
        p = find(host) if cmd in ("", "next", "previous") else None
        if not p or not p.get("seeks"): return ""
        if cmd: p["want"] = cmd; lock.notify_all()
        return "ok"

def setvol(host, pct):
    with lock:
        p = find(host) if PCT.fullmatch(pct) else None
        # reported as done right away; what the page says counts again once it had time to apply it
        if p: p.update(want=f"vol:{int(pct)}", vol=int(pct), muted=0, hold=time.time() + 1.5); lock.notify_all()
        return "ok" if p else ""

class H(http.server.BaseHTTPRequestHandler):
    def reply(self, body, ctype="text/plain"):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", ctype)
        self.end_headers(); self.wfile.write(body.encode())
    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(u.query)
        ch, host = q.get("ch", [""])[0], q.get("host", [""])[0]
        if ch not in OK: return self.reply("")
        if u.path == "/push":
            v = q.get("path", q.get("cmd", [""]))[0]
            if OK[ch].match(v): pending[ch] = v; return self.reply("ok")
            return self.reply("")
        if u.path == "/pop":
            seen[ch] = time.time()
            if q.get("ad", ["0"])[0] == "1": ad_seen[ch] = time.time()
            return self.reply(pending.pop(ch, ""))
        if u.path == "/ad":      # "1" while the userscript sees an ad playing
            return self.reply("1" if time.time() - ad_seen.get(ch, 0) < 2.5 else "0")
        if u.path == "/ctx":
            global playing_from
            if self.headers.get("Origin") == SPOTIFY:
                path, name = q.get("path", [""])[0], q.get("name", [""])[0]
                name = clean(name)
                playing_from = (path, name, time.time()) if PLAYLIST.fullmatch(path) and name else ("", "", 0)
            return self.reply("")
        if u.path == "/playlist":
            path, name, when = playing_from
            return self.reply(f"{path}\n{name}" if self.headers.get("X-Music-Viz") and time.time() - when < 10 else "")
        if u.path == "/alive":
            return self.reply("1" if time.time() - seen.get(ch, 0) < 3 else "0")
        if u.path == "/page": return self.reply(report(q, self.headers.get("User-Agent", "")))
        if u.path == "/want":
            try: return self.reply(wait_want(q.get("id", [""])[0]))
            except OSError: return            # the page went away meanwhile
        if u.path == "/vol": return self.reply(getvol(host))
        if u.path == "/src":
            if self.headers.get("X-Music-Viz"): source(q)
            return self.reply("")
        if u.path == "/from": return self.reply(getfrom(host) if self.headers.get("X-Music-Viz") else "")
        if u.path == "/seek":
            return self.reply(seek(host, q.get("ms", [""])[0], q.get("len", [""])[0]) if self.headers.get("X-Music-Viz") else "")
        if u.path == "/skip":
            return self.reply(skip(host, q.get("cmd", [""])[0]) if self.headers.get("X-Music-Viz") else "")
        if u.path == "/focus": return self.reply(focus(host) if self.headers.get("X-Music-Viz") else "")
        if u.path == "/at": return self.reply(getat(host) if self.headers.get("X-Music-Viz") else "")
        if u.path == "/playing": return self.reply(getplaying() if self.headers.get("X-Music-Viz") else "")
        if u.path == "/setvol":
            return self.reply(setvol(host, q.get("pct", [""])[0]) if self.headers.get("X-Music-Viz") else "")
        if u.path in ("/help", "/help/spotify"):      # (body class: the instructions for this system)
            page = open(os.path.join(HERE, "help-spotify.html" if u.path.endswith("spotify") else "help-browser.html"), encoding="utf-8").read()
            return self.reply(page.replace("{{OS}}", "mac" if sys.platform == "darwin" else "linux"), "text/html; charset=utf-8")
        if u.path in ("/music-viz.user.js", "/page-volume.user.js", "/soundcloud-nav.user.js"):
            return self.reply(open(os.path.join(HERE, "music-viz.user.js"), encoding="utf-8").read(), "text/javascript")
        if u.path == "/musicviz-nav.js":
            return self.reply(open(os.path.join(HERE, "musicviz-nav.js"), encoding="utf-8").read(), "text/javascript")
        if u.path in ("/safari/music-viz.user.js", "/safari/soundcloud-nav.user.js", "/safari/page-volume.user.js"):      # (Userscripts, macOS)
            return self.reply(open(os.path.join(HERE, "mac", "safari", "music-viz.user.js"), encoding="utf-8").read(), "text/javascript")
        self.reply("")
    def log_message(self, *a): pass
http.server.ThreadingHTTPServer(("127.0.0.1", 8974), H).serve_forever()
