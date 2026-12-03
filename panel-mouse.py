#!/usr/bin/env python3
"""Mouse input for the now-playing panel (started by nowplaying.sh).
nowplaying.sh saves every row it draws in <rundir>/row<N> (and the volume slot in
<rundir>/vol); the links in them say what each cell does:
  - dragging the volume bar changes the volume live; scrolling over it, by STEP % per notch
  - dragging or scrolling the progress bar moves the knob, and seeks once on release
  - turning or scrolling the record scratches it (scratch.py); the spinback button throws it back to the start
  - with Shift, scrolling and turning the record go FAST times as far
  - any other link is opened when clicked, as kitty used to do"""
import base64, fcntl, math, os, re, select, socket, struct, subprocess, sys, termios, threading, time, unicodedata, urllib.parse, urllib.request
import scratch
RUN, TX = sys.argv[1], int(sys.argv[2])           # state dir, text column
CTRL = VOL = 8     # rows of the progress bar and the volume (see geom)
CX, VX = TX, 1     # columns where they start
STEP = 1           # volume change per wheel notch, in %
SEEK = 2           # seconds per notch on the progress bar
SPIN = 1 / 8       # turns of the record per notch
FAST = 5           # times as much with Shift
VOL_W = 16         # width of the volume slot (volrow in nowplaying.sh)
SETTLE = 0.6       # seconds without a notch before nowplaying.sh gets the volume bar back
SETTLED = 0.4      # the same for the progress bar and the record, which then seek
KEEP = 3.0         # seconds a volume we set is trusted over the drawn one (redraws take a moment)
HERE = os.path.dirname(os.path.abspath(__file__))
OPENER = os.environ.get("MUSICVIZ_OPENER", os.path.join(HERE, "musicviz-url.sh"))
VOLUME = os.environ.get("MUSICVIZ_VOLUME", os.path.join(HERE, "volume.sh"))
RELAY = os.environ.get("MUSICVIZ_RELAY", "http://127.0.0.1:8974")
SPOTIFY = os.environ.get("MUSICVIZ_SPOTIFY", os.path.join(HERE, "spotify-open.sh"))
VOLBAR = os.environ.get("MUSICVIZ_VOLBAR") or os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "music-viz", "volbar")
SEEKBAR = os.environ.get("MUSICVIZ_SEEKBAR") or os.path.join(os.path.dirname(VOLBAR), "seekbar")
M, D = (f"\x1b[38;2;{os.environ.get(k) or v}m" for k, v in (("MUSICVIZ_MAIN", "255;94;241"), ("MUSICVIZ_DIM", "120;120;140")))
UL = "\x1b[4m\x1b[58:2::" + (os.environ.get("MUSICVIZ_ACCENT") or "94;241;255").replace(";", ":") + "m"      # an icon under the mouse
NOUL = "\x1b[24m\x1b[59m"
NARROW = "\uf053\uf054\uf04c\uf00d"      # icons no wider than a cell (in FiraCode Nerd Font): kitty draws them in one, not two
COLORS = os.path.join(os.path.dirname(VOLBAR), "colors")     # music-viz writes it again when a theme is picked
seen = [None]

def theme():
    """Takes on the colors of a theme picked while the panel runs."""
    global M, D, UL, VOLBAR, SEEKBAR
    try:
        at = os.stat(COLORS).st_mtime_ns
        if at == seen[0]: return
        new = dict(line.rstrip("\n").split("=", 1) for line in open(COLORS, encoding="utf-8") if "=" in line)
    except (OSError, UnicodeDecodeError, ValueError): return
    seen[0] = at
    M, D = (f"\x1b[38;2;{new.get(k) or v}m" for k, v in (("MUSICVIZ_MAIN", "255;94;241"), ("MUSICVIZ_DIM", "120;120;140")))
    UL = "\x1b[4m\x1b[58:2::" + (new.get("MUSICVIZ_ACCENT") or "94;241;255").replace(";", ":") + "m"
    VOLBAR, SEEKBAR = new.get("MUSICVIZ_VOLBAR") or VOLBAR, new.get("MUSICVIZ_SEEKBAR") or SEEKBAR
R = "\x1b[0m"
TOKEN = re.compile(r"\x1b\]8;;(.*?)\x1b\\|\x1b\[[0-9;?]*[A-Za-z]|(.)", re.S)
MOUSE = re.compile(rb"\x1b\[<(\d+);(-?\d+);(-?\d+)([Mm])")      # (outside the window, in a drag: below 0)
KEY = re.compile(rb"\x1b[\[O][ABCD]")             # arrow keys, and Enter and Escape: for visualizer.py
KEYS, VISUALIZER = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM), os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "music-viz-visualizer.sock")
KEYS.setblocking(False)
tty = os.open("/dev/tty", os.O_RDWR)
lock, mutex = open(os.path.join(RUN, "tty.lock"), "a"), threading.Lock()

def put(data):
    """Draws, but never inside something nowplaying.sh is still writing (see its tty.lock)."""
    with mutex:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try: os.write(tty, data)
        finally: fcntl.flock(lock, fcntl.LOCK_UN)

def width(ch):
    if unicodedata.combining(ch): return 0
    return 2 if unicodedata.east_asian_width(ch) in "WF" else 1

def icon(ch):
    """A Nerd Font icon (Private Use Area): kitty draws it over the space after it too, twice as wide."""
    o = ord(ch); return 0xE000 <= o <= 0xF8FF or o >= 0xF0000

def cells(text, col):
    """{column: url} for the linked cells of a drawn row starting at col. An icon's link takes in the space after
    it, where kitty draws its right half: else a click on that half does nothing."""
    out, url, wide = {}, "", ""
    for m in TOKEN.finditer(text):
        ch = m.group(2)
        if ch is None:
            if m.group(1) is not None: url = m.group(1)
            continue
        if not url and ch == " " and wide: out[col] = wide
        wide = url if url and icon(ch) else ""
        for _ in range(width(ch)):
            if url: out[col] = url
            col += 1
    return out

def load(row):
    out = {}
    for name, col in ((f"row{row}", CX if row in (CTRL, VOL) else TX),) + ((("vol", VX),) if row == VOL else ()):
        try: out.update(cells(open(os.path.join(RUN, name), encoding="utf-8").read(), col))
        except (OSError, UnicodeDecodeError): pass
    return out

HOVER, OSC8, ST = os.path.join(RUN, "hover"), "\x1b]8;;", "\x1b\\"
COLOR = re.compile(r"\x1b\[38;2;[0-9;]*m")

def lit(text, url):
    """text with its link to url underlined and in the main color. An icon (one character, with a space after it in
    the link or right after it) keeps its color, and is underlined in the accent color: with that space, as kitty
    draws it over both cells, unless it fits in one. nowplaying.sh's lit() does the same, so the row stays lit when
    it draws it again."""
    start = OSC8 + url + ST; a = text.find(start)
    if not url or a < 0: return text
    a += len(start); b = text.find(OSC8 + ST, a)
    if b < 0: return text
    e = b + len(OSC8 + ST); icon = re.fullmatch(r"( ?)(\S)( ?)", text[a:b])
    if icon and (icon.group(3) or text[e:e + 1] == " "):
        g = icon.group(2); one = g in NARROW
        if icon.group(3): return text[:a] + icon.group(1) + UL + g + (NOUL + " " if one else " " + NOUL) + text[b:]
        return text[:a] + UL + g + (NOUL + text[b:] if one else text[b:e] + " " + NOUL + text[e + 1:])
    before = COLOR.findall(text[:a]); back = before[-1] if before else "\x1b[39m"
    return text[:a] + "\x1b[4m" + M + text[a:b] + "\x1b[24m" + back + text[b:]

hover = [0, ""]      # the text row and link under the mouse
shape = [""]         # the mouse pointer: kitty's own, or the hand

def point(x, y):
    """Lights the link under the mouse in the text rows (the audio apps, the track's title, artist and album) and
    the icons at the top, and shows the hand over whatever can be clicked (not the volume and progress bars)."""
    geom()                                        # where the text is now: it moves with the record
    link = load(y).get(x, "") if y >= 1 else ""
    hand = "pointer" if link and not link.startswith(("musicviz://vol/", "musicviz://seek/")) else ""
    if hand != shape[0]: shape[0] = hand; put(f"\x1b]22;{hand}\x1b\\".encode())
    url = "" if y < 1 or (y >= CTRL and y != VOL) else link      # (the progress bar's row: not lit)
    if url.startswith(("musicviz://vol/", "musicviz://seek/")): url = ""
    if [y if url else 0, url] == hover: return
    old = hover[0]; hover[:] = [y if url else 0, url]
    try:
        with open(HOVER, "w", encoding="utf-8") as f: f.write(url + "\n")
    except OSError: pass
    for r in {old, hover[0]} - {0}:
        try: text = open(os.path.join(RUN, f"row{r}"), encoding="utf-8").read()
        except (OSError, UnicodeDecodeError): continue
        shown = lit(text, url) if r == hover[0] else text
        put((f"\x1b[{r};{CX}H{shown}" if r == VOL else f"\x1b[{r};{TX}H\x1b[K{shown}").encode())      # (the buttons: not over the volume)

def param(url, name):
    return urllib.parse.parse_qs(url.partition("?")[2]).get(name, [""])[0]

def bar_at(m, x):
    """(kind, first column, last column, url) when column x is on a draggable bar."""
    k = re.match(r"musicviz://(vol|seek)/", m.get(x, ""))
    if not k: return None
    on = lambda c: m.get(c, "").startswith(k.group(0))
    a = b = x
    while on(a - 1): a -= 1
    while on(b + 1): b += 1
    return k.group(1), a, b, m[x]

def vol_bar():
    """The volume bar as drawn right now, like bar_at(), or None."""
    try: m = cells(open(os.path.join(RUN, "vol"), encoding="utf-8").read(), VX)
    except (OSError, UnicodeDecodeError): return None
    return next((bar_at(m, x) for x in m if bar_at(m, x)), None)

def setparam(url, name, val):
    return re.sub(rf"([?&]{name}=)[^&]*", lambda q: q.group(1) + str(val), url)

def opener(url):
    if url.startswith("musicviz://"): return [OPENER, url]
    if url.startswith("https://open.spotify.com/"): return [SPOTIFY, url]
    if url.startswith("https://"): return ["xdg-open", url]

def launch(url, wait=False):
    cmd = opener(url)
    if not cmd: return
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if wait: subprocess.run(cmd, timeout=5, **kw)
        else: subprocess.Popen(cmd, start_new_session=True, **kw)
    except (OSError, subprocess.TimeoutExpired): pass

def page_volume(url):
    """Sets a web page's volume through the relay: far quicker than the scripts. False if no page takes it."""
    if not re.match(r"musicviz://vol/(firefox|chrom|brave|librewolf|google-chrome|microsoft-edge|vivaldi|opera|safari)", url): return False
    q = urllib.parse.urlencode({"host": param(url, "site"), "pct": param(url, "pct")})
    try:
        r = urllib.request.Request(f"{RELAY}/setvol?{q}", headers={"X-Music-Viz": "1"})
        with urllib.request.urlopen(r, timeout=1) as f: return f.read() == b"ok"
    except OSError: return False

class Bar:
    """The volume or progress bar while it is being changed: nowplaying.sh leaves it alone as long as
    the flag file exists. Values go out one at a time, newest only, so a slow app never lags behind."""
    def __init__(self, kind):
        self.kind, self.flag = kind, os.path.join(RUN, "drag-" + kind)
        self.cond, self.todo, self.held, self.flagged = threading.Condition(), None, False, False
        self.val, self.mine = None, ("", 0, 0.0)          # shown value; last volume set: whose, what, when
        threading.Thread(target=self.work, daemon=True).start()
    def hold(self, bar):
        _, self.a, self.b, self.url = bar; self.val = None; self.unmuted = False
        with self.cond:
            self.held = self.flagged = True; open(self.flag, "w").close()
    def release(self):
        with self.cond: self.held = False; self.cond.notify()
    def send(self, name):
        with self.cond: self.todo = setparam(self.url, name, self.val); self.cond.notify()
    def work(self):
        while True:
            with self.cond:
                self.cond.wait_for(lambda: self.todo or (self.flagged and not self.held))
                url, self.todo = self.todo, None
                if not url:                               # all sent and let go: hand the bar back
                    self.flagged = False
                    try: os.unlink(self.flag)
                    except OSError: pass
                    continue
            if self.kind == "vol" and page_volume(url):
                if not self.unmuted:                      # once per scroll or drag, in case the mixer muted it
                    self.unmuted = True
                    subprocess.Popen([VOLUME, "unmute", re.sub(r"musicviz://vol/([^?]*).*", r"\1", url)], stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            else: launch(url, wait=True)
    def picture(self, val):
        """Draws the volume bar from the pictures nowplaying.sh uses. False if there are none."""
        f = os.path.join(VOLBAR, f"{val}.png")
        if self.b - self.a != 8 or not os.path.exists(f): return False
        pic = f"\x1b_Ga=T,f=100,t=f,i=7002,p=1,c=9,r=1,C=1,q=2;{base64.b64encode(f.encode()).decode()}\x1b\\"
        put(f"\x1b[{VOL};{self.a}H{' ' * 9}\x1b[{VOL};{self.a}H{pic}\x1b[{VOL};{self.b + 1}H {D}{f'{val}%':<4}{R}".encode())
        return True
    def draw(self, knob, tail):
        n = self.b - self.a + 1
        put(f"\x1b[{VOL if self.kind == 'vol' else CTRL};{self.a}H{M}{'━' * knob}●{D}{'─' * (n - knob - 1)}{R}{tail}".encode())
    def position(self, sec, total):
        """Draws the progress bar at sec seconds, to the pixel if nowplaying.sh made the pictures."""
        n = self.b - self.a + 1; part = max(0.0, min(1.0, sec / total)) if total else 0.0; s = int(sec)
        f = lambda s: f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"      # like fmt in nowplaying.sh
        t = f(total); e = f(s).rjust(len(t))                 # time left of the bar, length right of it
        tail = f"  {D}{t}{R}\x1b[K\x1b[{CTRL};{self.a - 2 - len(e)}H{D}{e}{R}"; pic = os.path.join(SEEKBAR, f"{n}-knob.png")
        if not os.path.exists(pic): return self.draw(min(n - 1, int(part * n)), tail)
        w = n * 10; x = w - min(w - 5, max(5, round(part * w)))      # the knob stays whole at both ends
        put((f"\x1b[{CTRL};{self.a}H\x1b_Ga=T,f=100,t=f,i=7003,p=1,x={x},y=0,w={w},h=20,c={n},r=1,C=1,q=2;"
             f"{base64.b64encode(pic.encode()).decode()}\x1b\\\x1b[{CTRL};{self.b + 1}H{tail}").encode())
    def move(self, x, px, cell):                          # drag to column x, pixel px
        n = self.b - self.a + 1; i = max(0, min(n - 1, x - self.a))
        if self.kind == "vol": return self.volume(i * 100 // max(1, n - 1))
        total = int(param(self.url, "len") or 0); part = (px / cell[0] - (self.a - 1)) / n
        self.val = int(max(0.0, min(1.0, part)) * max(0, total - 1)); self.position(self.val if not 0 <= part <= 1 else part * total, total)
    def drop(self):                                       # end of a drag
        if self.kind == "seek": self.send("pos")
        self.release()
    def volume(self, val):
        if val == self.val: return
        self.val = val
        if not self.picture(val): self.draw((val * (self.b - self.a) + 50) // 100, f" {D}{f'{val}%':<4}{R}")
        self.mine = (self.whose(self.url), val, time.monotonic()); self.send("pct")
    @staticmethod
    def whose(url): return re.sub(r"[?&](pct|cur)=[^&]*", "", url)
    def scroll(self, bar, up, step):
        """One wheel notch. bar: the drawn bar for the first notch of a scroll, None for the next ones."""
        if bar:
            who, val, when = self.mine; cur = param(bar[3], "cur")
            if who == self.whose(bar[3]) and time.monotonic() - when < KEEP: cur = val
            elif cur.isdigit(): cur = int(cur)
            else: return False
        else: cur = self.val
        new = cur + step if up else cur - step
        new = max(0, min(100, new))
        if (up and cur >= 100) or new == cur: return not bar      # at the end: nothing to do
        if bar: self.hold(bar)
        self.volume(new); return True

def cellsize():
    """Pixel size of a cell; the mouse is reported in pixels."""
    rows, cols, w, h = struct.unpack("HHHH", fcntl.ioctl(tty, termios.TIOCGWINSZ, b"\0" * 8))
    return (w / cols, h / rows) if w and h else (10.0, 20.0)

def geom():
    """Reads where things are: nowplaying.sh fits them to the height of the pane."""
    global CTRL, VOL, TX, CX, VX
    try: c, w, h, x, r, tx, cx, vx, v = (int(n) for n in open(os.path.join(RUN, "geom")).read().split())
    except (OSError, ValueError): return
    CTRL, VOL, TX, CX, VX = c, v, tx, cx, vx
    Record.W, Record.H, Record.COL, Record.ROW = w, h, x + 1, r

class Record:
    """The record in the hand. Drawn by nowplaying.sh in the WxH cells from column COL, row ROW on."""
    COL, ROW, W, H = 2, 1, 14, 7
    def __init__(self, deck):
        self.deck, self.flag, self.n = deck, os.path.join(RUN, "drag-rec"), 0
        self.left = None                                  # picture still there from the last time
    def size(self, cell):
        """Pixels across the record: kitten icat keeps it round in its WxH cells, and puts it at their top left."""
        return min(self.W * cell[0], self.H * cell[1])
    def polar(self, px, py, cell):
        d = self.size(cell) / 2
        x = px - (self.COL - 1) * cell[0] - d; y = py - (self.ROW - 1) * cell[1] - d
        return math.atan2(y, x), math.hypot(x, y)
    def on(self, px, py, cell): return self.polar(px, py, cell)[1] <= self.size(cell) / 2
    def grab(self, px, py, cell):
        bar = next((b for b in (bar_at(m, x) for m in (load(CTRL),) for x in m) if b and b[0] == "seek"), None)
        now = self.deck.now()                             # no progress bar: an ad, nothing playing, can't seek
        empty = ""                                        # nothing playing: the empty record's directory
        if not now:
            try: empty = open(os.path.join(RUN, "empty"), encoding="utf-8").read()
            except (OSError, UnicodeDecodeError): pass
        if empty:
            if not self.deck.grab_empty(): return False
            now, self.bar, self.total = ["", "Paused", "", "", "", empty, "0"], None, 0
        elif not bar or not now or not self.deck.grab(int(param(bar[3], "len") or 0)): return False
        else: self.bar = bars["seek"]; self.bar.hold(bar); self.total = self.deck.length
        open(self.flag, "w").close(); self.n += 1
        self.angle = self.polar(px, py, cell)[0]; self.turned = 0.0
        d = os.path.join(now[5], "frames")
        try: self.frames = sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".png"))
        except OSError: self.frames = []
        if len(self.frames) != 36: self.frames = []
        try: self.start = (float(now[7] or time.time()) - float(now[6])) / 1.8 % 1      # (7: when it was paused)
        except (ValueError, IndexError): self.start = 0.0
        self.shown = None; self.draw(); return True
    def take(self, px, py, cell):                         # from the wheel into the hand
        self.angle = self.polar(px, py, cell)[0]; self.deck.tau = scratch.TAU
    def spin(self, rev):                                  # wheel notch
        self.deck.top = scratch.TOP * (FAST if abs(rev) > SPIN else 1); self.deck.tau = scratch.GLIDE; self.deck.turn(rev); self.follow()
    def back(self):                                       # the spinback button
        if not self.grab(0.0, 0.0, cellsize()): return
        self.deck.spinback()                              # (the empty record has no start: it's just thrown back a few turns)
        def run():
            while self.deck.held:
                self.turned = (self.deck.x - self.deck.edge) / scratch.RATE / scratch.TURN; self.draw()
                if self.bar: self.bar.position(self.deck.back_at(), self.total)
                time.sleep(0.016)
            self.release()
        threading.Thread(target=run, daemon=True).start()
    def follow(self):                                     # draws where the sound is
        pos = self.deck.heard(); self.turned = (pos - self.deck.pos0) / scratch.TURN; self.draw()
        if self.total > 0: self.bar.position(max(0.0, pos), self.total)
    def move(self, px, py, cell, n=1):                    # n: 1, or FAST with Shift
        a, r = self.polar(px, py, cell)
        if r < 8: return                                  # at the spindle the angle means nothing
        d = (a - self.angle + math.pi) % (2 * math.pi) - math.pi; self.angle = a
        self.deck.top = scratch.TOP * n; pos = self.deck.turn(n * d / (2 * math.pi)); self.turned = (pos - self.deck.pos0) / scratch.TURN
        self.draw()
        if self.total > 0: self.bar.position(pos, self.total)
    def draw(self):
        if not self.frames: return
        i = int((self.start + self.turned) * 36) % 36
        if i == self.shown: return
        new, old = 7100 + i, self.shown
        path = base64.b64encode(self.frames[i].encode()).decode()
        cell = cellsize(); fit = f"r={self.H}" if self.W * cell[0] >= self.H * cell[1] else f"c={self.W}"     # round, as icat draws it
        s = f"\x1b[{self.ROW};{self.COL}H\x1b_Ga=T,f=100,t=f,i={new},p=1,{fit},C=1,q=2;{path}\x1b\\"
        for k in (7001, 7100 + self.left if self.left is not None else 0) if old is None else (7100 + old,):
            if k and k != new: s += f"\x1b_Ga=d,d=I,i={k},q=2\x1b\\"
        self.left = None
        put(s.encode()); self.shown = i
    def release(self):
        self.deck.release(); threading.Thread(target=self.finish, args=(self.shown, self.n), daemon=True).start()
    def finish(self, shown, n):                              # back to nowplaying.sh once the player is back
        while self.deck.busy: time.sleep(0.02)
        try:
            if shown is not None:                         # nowplaying.sh draws its record again, and carries on from this angle
                with open(os.path.join(RUN, "let-go"), "w") as f: f.write(f"{shown}\n")
            os.unlink(self.flag)
        except OSError: pass
        self.left = shown
        if self.bar: self.bar.release()
        time.sleep(1.2)                                   # until nowplaying.sh has drawn the spinning one
        if shown is not None and self.n == n: self.left = None; put(f"\x1b_Ga=d,d=I,i={7100 + shown},q=2\x1b\\".encode())

bars = {}

def main():
    old = termios.tcgetattr(tty); new = termios.tcgetattr(tty)
    new[3] &= ~(termios.ICANON | termios.ECHO); new[6][termios.VMIN] = 1; new[6][termios.VTIME] = 0
    termios.tcsetattr(tty, termios.TCSANOW, new); theme()
    os.write(tty, b"\x1b[?1003h\x1b[?1016h")      # report presses, drags, releases and moves, in pixels
    buf, drag, pressed, until = b"", None, "", 0.0  # until: when the current scroll counts as over
    bars.update((k, Bar(k)) for k in ("vol", "seek")); vol = bars["vol"]
    record, turning = Record(scratch.Deck(RUN)), False
    seek, what = bars["seek"], ""                   # what: the thing being scrolled, "vol", "seek" or "rec"
    def done():                                     # the scroll is over
        nonlocal what, until
        if what == "rec": record.release()
        elif what == "seek": seek.drop()
        elif what == "vol": vol.release()
        what, until = "", 0.0
    def notch(x, y, px, py, cell, up, n):           # n: 1, or FAST with Shift
        nonlocal what, until
        over = "rec" if record.on(px, py, cell) else "vol" if y == VOL and VX <= x < VX + VOL_W else "seek" if y == CTRL else ""
        if what and over != what: done()
        sign = 1 if up else -1
        if over == "vol":
            bar = None if what else vol_bar()
            if (what or bar) and vol.scroll(bar, up, STEP * n): what, until = over, time.monotonic() + SETTLE
        elif over == "rec":
            if not what and not record.grab(px, py, cell): return
            what, until = over, time.monotonic() + SETTLED; record.spin(sign * SPIN * n)
        elif over == "seek":
            if not what:
                bar = bar_at(load(CTRL), x); now = record.deck.now()
                if not bar or bar[0] != "seek" or not now or record.deck.busy: return
                seek.hold(bar); seek.val = int(record.deck.where(now))
            total = int(param(seek.url, "len") or 0)
            what, until = over, time.monotonic() + SETTLED
            seek.val = max(0, min(total - 1, seek.val + sign * SEEK * n)); seek.position(seek.val, total)
    try:
        while True:
            if until:
                wait = max(0.0, until - time.monotonic())
                if not select.select([tty], [], [], 0.016 if what == "rec" else wait)[0]:
                    if what == "rec": record.follow()
                    if time.monotonic() >= until and (what != "rec" or record.deck.still()): done()
                    continue
            try: data = os.read(tty, 4096)
            except OSError: break
            if not data: break
            theme()
            for k in KEY.findall(data) or [k for k in (data,) if k in (b"\r", b"\n", b"\x1b")]:
                try: KEYS.sendto(k, VISUALIZER)
                except OSError: pass
            if data == b" ":                               # play or pause
                now = record.deck.now(); player = now[0] if now else ""
                try: player = player or open(os.path.join(RUN, "last"), encoding="utf-8").read()      # nothing playing: the last one
                except (OSError, UnicodeDecodeError): pass
                if player: launch(f"musicviz://ctl/{player}?cmd=play-pause")
            buf += data; last = 0
            for m in MOUSE.finditer(buf):
                last = m.end(); b, px, py = (int(g) for g in m.groups()[:3]); up = m.group(4) == b"m"
                if not b & 32: geom()                      # not in the middle of a drag
                cell = cellsize(); x, y = int(px // cell[0]) + 1, int(py // cell[1]) + 1
                if b & 64:                                 # wheel: 64 up, 65 down, 66/67 sideways
                    if drag or turning or (b & 2 and not b & 4): continue
                    notch(x, y, px, py, cell, not b & 1, FAST if b & 4 else 1)
                    continue
                if b & 256: point(0, 0); continue          # mouse left the window
                if b & 32 and b & 3 == 3:                  # moved, no button held
                    if not drag and not turning: point(x, y)
                    continue
                if b & 128 or b & 3: continue              # side, middle and right buttons
                if turning:
                    if up or not b & 32: record.release(); turning = False      # (a press: the release got lost)
                    else: record.move(px, py, cell, FAST if b & 4 else 1); continue
                    if up: continue
                if not up and not b & 32:
                    if what == "rec" and record.on(px, py, cell): record.take(px, py, cell); what, until, turning = "", 0.0, True; continue
                    if what: done()
                    if record.on(px, py, cell) and record.grab(px, py, cell): turning = True; continue
                if up:
                    if drag: drag.move(x, px, cell); drag.drop(); drag = None
                    elif pressed and load(y).get(x) == pressed:
                        if not pressed.startswith("musicviz://spinback/"): launch(pressed)
                        elif not what and not turning: record.back()
                    pressed = ""
                elif b & 32:
                    if drag: drag.move(x, px, cell)
                else:
                    row = load(y); bar = bar_at(row, x)
                    if drag: drag.drop()
                    drag, pressed = (bars[bar[0]], "") if bar else (None, row.get(x, ""))
                    if drag: drag.hold(bar); drag.move(x, px, cell)
            buf = buf[last:][-64:]
    finally:
        try:
            os.write(tty, b"\x1b]22;\x1b\\\x1b[?1003l\x1b[?1002l\x1b[?1016l")
            termios.tcsetattr(tty, termios.TCSANOW, old)
        except (OSError, termios.error): pass      # terminal already closed
        record.deck.release(); record.deck.stop()
        for k in ("drag-vol", "drag-seek", "drag-rec", "hover"):
            try: os.unlink(os.path.join(RUN, k))
            except OSError: pass

if __name__ == "__main__":
    import signal
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
    signal.signal(signal.SIGHUP, lambda *a: sys.exit(0))
    main()
