#!/usr/bin/env python3
"""Mouse input for the now-playing panel (started by nowplaying.sh).
nowplaying.sh saves every row it draws in <rundir>/row<N> (and the volume slot in
<rundir>/vol); the links in them say what each cell does:
  - dragging the volume bar changes the volume live; scrolling over it, by STEP % per notch
  - dragging the progress bar moves the knob, and seeks once on release
  - any other link is opened when clicked, as kitty used to do"""
import base64, os, re, select, subprocess, sys, termios, threading, time, unicodedata, urllib.parse, urllib.request
RUN, TX = sys.argv[1], int(sys.argv[2])           # state dir, text column
STEP = 1           # volume change per wheel notch, in %
VOL_W = 16         # width of the volume slot (volrow in nowplaying.sh)
SETTLE = 0.6       # seconds without a notch before nowplaying.sh gets the volume bar back
KEEP = 3.0         # seconds a volume we set is trusted over the drawn one (redraws take a moment)
HERE = os.path.dirname(os.path.abspath(__file__))
OPENER = os.environ.get("MUSICVIZ_OPENER", os.path.join(HERE, "musicviz-url.sh"))
VOLUME = os.environ.get("MUSICVIZ_VOLUME", os.path.join(HERE, "volume.sh"))
RELAY = os.environ.get("MUSICVIZ_RELAY", "http://127.0.0.1:8974")
SPOTIFY = os.environ.get("MUSICVIZ_SPOTIFY", os.path.join(HERE, "spotify-open.sh"))
VOLBAR = os.environ.get("MUSICVIZ_VOLBAR") or os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "music-viz", "volbar")
M, D = (f"\x1b[38;2;{os.environ.get(k) or v}m" for k, v in (("MUSICVIZ_MAIN", "255;94;241"), ("MUSICVIZ_DIM", "120;120;140")))
R = "\x1b[0m"
TOKEN = re.compile(r"\x1b\]8;;(.*?)\x1b\\|\x1b\[[0-9;?]*[A-Za-z]|(.)", re.S)
MOUSE = re.compile(rb"\x1b\[<(\d+);(\d+);(\d+)([Mm])")
tty = os.open("/dev/tty", os.O_RDWR)

def width(ch):
    if unicodedata.combining(ch): return 0
    return 2 if unicodedata.east_asian_width(ch) in "WF" else 1

def cells(text, col):
    """{column: url} for the linked cells of a drawn row starting at col."""
    out, url = {}, ""
    for m in TOKEN.finditer(text):
        if m.group(2) is None:
            if m.group(1) is not None: url = m.group(1)
            continue
        for _ in range(width(m.group(2))):
            if url: out[col] = url
            col += 1
    return out

def load(row):
    out = {}
    for name, col in ((f"row{row}", TX),) + ((("vol", 1),) if row == 7 else ()):
        try: out.update(cells(open(os.path.join(RUN, name), encoding="utf-8").read(), col))
        except (OSError, UnicodeDecodeError): pass
    return out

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
    try: m = cells(open(os.path.join(RUN, "vol"), encoding="utf-8").read(), 1)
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
    if not re.match(r"musicviz://vol/(firefox|chrom|brave|librewolf|google-chrome|microsoft-edge|vivaldi|opera)", url): return False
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
        os.write(tty, f"\x1b[7;{self.a}H{' ' * 9}\x1b[7;{self.a}H{pic}\x1b[7;{self.b + 1}H {D}{f'{val}%':<4}{R}".encode())
        return True
    def draw(self, knob, tail):
        n = self.b - self.a + 1
        os.write(tty, f"\x1b[7;{self.a}H{M}{'━' * knob}●{D}{'─' * (n - knob - 1)}{R}{tail}".encode())
    def move(self, x):                                    # drag to column x
        n = self.b - self.a + 1; i = max(0, min(n - 1, x - self.a))
        if self.kind == "vol": return self.volume(i * 100 // max(1, n - 1))
        total = int(param(self.url, "len") or 0); self.val = (2 * i + 1) * total // (2 * n)
        f = lambda s: f"{s // 60}:{s % 60:02d}"
        self.draw(i, f"  {D}{f(self.val)} / {f(total)}{R}\x1b[K")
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
    def scroll(self, bar, up):
        """One wheel notch. bar: the drawn bar for the first notch of a scroll, None for the next ones."""
        if bar:
            who, val, when = self.mine; cur = param(bar[3], "cur")
            if who == self.whose(bar[3]) and time.monotonic() - when < KEEP: cur = val
            elif cur.isdigit(): cur = int(cur)
            else: return False
        else: cur = self.val
        new = cur + STEP if up else cur - STEP
        new = max(0, min(100, new))
        if (up and cur >= 100) or new == cur: return not bar      # at the end: nothing to do
        if bar: self.hold(bar)
        self.volume(new); return True

def main():
    old = termios.tcgetattr(tty); new = termios.tcgetattr(tty)
    new[3] &= ~(termios.ICANON | termios.ECHO); new[6][termios.VMIN] = 1; new[6][termios.VTIME] = 0
    termios.tcsetattr(tty, termios.TCSANOW, new)
    os.write(tty, b"\x1b[?1002h\x1b[?1006h")      # report presses, drags, releases
    buf, drag, pressed, until = b"", None, "", 0.0  # until: when the current scroll counts as over
    bars = {k: Bar(k) for k in ("vol", "seek")}; vol = bars["vol"]
    try:
        while True:
            if until and not select.select([tty], [], [], max(0, until - time.monotonic()))[0]:
                vol.release(); until = 0.0
            try: data = os.read(tty, 4096)
            except OSError: break
            if not data: break
            buf += data; last = 0
            for m in MOUSE.finditer(buf):
                last = m.end(); b, x, y = (int(g) for g in m.groups()[:3]); up = m.group(4) == b"m"
                if b & 64:                                 # wheel: 64 up, 65 down, 66/67 sideways
                    if drag or b & 2 or y != 7 or x > VOL_W: continue
                    bar = None if until else vol_bar()
                    if (until or bar) and vol.scroll(bar, not b & 1): until = time.monotonic() + SETTLE
                    continue
                if b & 128 or b & 3: continue              # side, middle and right buttons
                if up:
                    if drag: drag.move(x); drag.drop(); drag = None
                    elif pressed and load(y).get(x) == pressed: launch(pressed)
                    pressed = ""
                elif b & 32:
                    if drag: drag.move(x)
                else:
                    row = load(y); bar = bar_at(row, x)
                    if drag: drag.drop()
                    if until: vol.release(); until = 0.0
                    drag, pressed = (bars[bar[0]], "") if bar else (None, row.get(x, ""))
                    if drag: drag.hold(bar); drag.move(x)
            buf = buf[last:][-64:]
    finally:
        try:
            os.write(tty, b"\x1b[?1002l\x1b[?1006l")
            termios.tcsetattr(tty, termios.TCSANOW, old)
        except (OSError, termios.error): pass      # terminal already closed
        for k in ("vol", "seek"):
            try: os.unlink(os.path.join(RUN, "drag-" + k))
            except OSError: pass

if __name__ == "__main__":
    import signal
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
    signal.signal(signal.SIGHUP, lambda *a: sys.exit(0))
    main()
