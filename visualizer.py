#!/usr/bin/env python3
"""The visualizer under the panel. The bar below it has arrows to cycle through them, the name between them opens
the menu, which Enter opens too, and a button opens the themes. Left and Right cycle too;
Up and Down go from group to group. Space plays or pauses.
The first is cava. The others are live takes on the visualizers of LSaO (Linear Spectrum and Oscilloscope
Visualizer) by Aaron F. Bianchi, https://github.com/aaronfbianchi/LSaO-visualizer, drawn with braille dots.
They were written from its description: none of its code is used."""
import array, collections, fcntl, math, os, pty, re, select, signal, socket, struct, subprocess, sys, termios, threading, time, traceback, tty
RATE, FPS = 44100, 30
KEEP = RATE * 4                    # bytes of sound kept: one second of 16 bit stereo
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "music-viz")
CONFIG = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
CAVA = os.environ.get("MUSICVIZ_CAVA", "")                 # cava's config; "" = its own
MOUSE = re.compile(rb"\x1b\[<(\d+);(-?\d+);(-?\d+)([Mm])")      # in pixels (outside the window: below 0)
# the end of some output when it's cut off inside an escape sequence or a character
CUT = re.compile(rb"(?:\x1b(?:\[[0-?]*[ -/]*|[()*+]|\][^\x07\x1b]*\x1b?)?|[\xc2-\xdf]|[\xe0-\xef][\x80-\xbf]?|[\xf0-\xf4][\x80-\xbf]{0,2})$")
DIM, MAIN = (f"\x1b[38;2;{os.environ.get(k) or v}m" for k, v in (("MUSICVIZ_DIM", "120;120;140"), ("MUSICVIZ_MAIN", "255;94;241")))
UL = "\x1b[4m\x1b[58:2::" + (os.environ.get("MUSICVIZ_ACCENT") or "94;241;255").replace(";", ":") + "m"      # underlined in the accent color
NOUL = "\x1b[24m\x1b[59m"
NARROW = "\uf053\uf054\uf04c\uf00d"      # icons no wider than a cell (in FiraCode Nerd Font): kitty draws them in one, not two
COLORS = os.path.join(CACHE, "colors")                    # music-viz writes it again when a theme is picked
HERE = os.path.dirname(os.path.realpath(__file__))
THEMES = [os.path.join(CONFIG, "music-viz", "themes"), os.path.join(HERE, "themes")]     # yours first
GRAD = []                          # the bar colors, bottom to top
NAME = 27                          # width of the name in the bar
KEY = re.compile(rb"\x1b[\[O]([ABCD])")
KEYS = {b"A": "up", b"B": "down", b"C": "right", b"D": "left"}
RUNDIR = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
EXTRA = "-extra-" + os.environ["MUSICVIZ_EXTRA"] if os.environ.get("MUSICVIZ_EXTRA") else ""      # a player made in another window
OPENER = os.path.join(HERE, "musicviz-url.sh")
FRAME = b"\x1b[39;49m\x1b(B\x1b[m"                       # how ncurses ends each of cava's frames
INPUTS = [0]                       # and the socket where panel-mouse.py passes on keys
SOCKET = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "music-viz-visualizer" + EXTRA + ".sock")
BIT = ((1, 8), (2, 16), (4, 32), (64, 128))                # braille: value of the dot in row y, column x of a cell
RUN = [[[sum(BIT[k][x] for k in range(a, b + 1)) for b in range(4)] for a in range(4)] for x in range(2)]
NIB = [[sum(BIT[k][x] for k in range(4) if n >> k & 1) for n in range(16)] for x in range(2)]
CHARS = [chr(0x2800 + n) for n in range(256)]
BAYER = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))
STATE = {}                         # what a visualizer remembers between frames


class Audio:
    """The last second of what the default output plays."""
    def __init__(self):
        self.buf, self.lock, self.proc, self.run = bytearray(KEEP), threading.Lock(), None, 0
        self.peak = self.gain = 1.0; self.silent = True; self.on = False
    def start(self):
        if self.on: return
        self.on = True; self.run += 1
        threading.Thread(target=self.read, args=(self.run,), daemon=True).start()
    def stop(self):
        self.on = False; self.run += 1
        if self.proc and self.proc.poll() is None: self.proc.terminate()
    @staticmethod
    def output():
        """The default output's name, or "" if pactl can't tell."""
        try: return subprocess.run(["pactl", "get-default-sink"], capture_output=True, text=True, timeout=2).stdout.strip()
        except (OSError, subprocess.TimeoutExpired): return ""
    def follow(self, p, sink, run):
        """Ends the recording when the default output changes (headphones plugged in, another device picked), so that
        read() starts it again on the new one: the node.* properties keep it on the one it started on."""
        while self.run == run and p.poll() is None:
            time.sleep(1.5)
            if self.output() not in ("", sink) and p.poll() is None: p.terminate(); return
    def read(self, run):
        while self.run == run:
            sink = self.output()      # by name: @DEFAULT_MONITOR@ is only looked up once
            # the node.* properties: never another source (like a microphone)
            try: p = subprocess.Popen(["parec", "--format=s16le", f"--rate={RATE}", "--channels=2", "--latency-msec=20",
                     f"--device={sink + '.monitor' if sink else '@DEFAULT_MONITOR@'}", "--stream-name=visualizer",
                     "--property=node.dont-reconnect=true", "--property=node.dont-fallback=true", "--property=node.dont-move=true"],
                     stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
            except OSError: return
            self.proc, left = p, b""
            threading.Thread(target=self.follow, args=(p, sink, run), daemon=True).start()
            while self.run == run:
                data = p.stdout.read(8192)
                if not data: break
                data = left + data; cut = len(data) // 4 * 4; data, left = data[:cut], data[cut:]
                with self.lock:
                    self.buf += data; del self.buf[:-KEEP]
            switched = self.output() not in ("", sink)
            if p.poll() is None: p.terminate()
            p.wait(); time.sleep(0 if switched else 1)
    def last(self, n):
        """The last n samples: left, right."""
        with self.lock: data = bytes(self.buf[-4 * n:])
        a = array.array("h"); a.frombytes(data)
        return a[::2], a[1::2]
    def level(self):
        """Sets the gain so that the loudest of late fills the picture."""
        l, r = self.last(2048); now = max(max(l), -min(l), max(r), -min(r))
        self.silent = now < 30; self.peak = max(now, self.peak * 0.985, 1500); self.gain = 1 / self.peak
    def mono(self, n):
        l, r = self.last(n); k = self.gain / 2
        return [(a + b) * k for a, b in zip(l, r)]


class Canvas:
    def __init__(self, cols, rows):
        self.cols, self.rows, self.w, self.h = cols, rows, cols * 2, rows * 4
        self.c = [bytearray(cols) for _ in range(rows)]
    def dot(self, x, y):
        x, y = int(x), int(y)
        if 0 <= x < self.w and 0 <= y < self.h: self.c[y >> 2][x >> 1] |= BIT[y & 3][x & 1]
    def line(self, x0, y0, x1, y1):
        n = max(1, min(400, int(max(abs(x1 - x0), abs(y1 - y0))))); dx, dy = (x1 - x0) / n, (y1 - y0) / n
        for i in range(n + 1): self.dot(x0 + dx * i, y0 + dy * i)
    def path(self, points):
        old = None
        for p in points:
            if old: self.line(*old, *p)
            old = p
    def column(self, x, y0, y1):
        y0, y1 = sorted((int(y0), int(y1))); y0, y1 = max(0, y0), min(self.h - 1, y1)
        if not 0 <= x < self.w or y0 > y1: return
        for r in range(y0 >> 2, (y1 >> 2) + 1):
            self.c[r][x >> 1] |= RUN[x & 1][max(y0, r * 4) - r * 4][min(y1, r * 4 + 3) - r * 4]


TWIDDLES, WINDOWS = {}, {}

def fft(x):
    n = len(x)
    if n == 1: return x
    if n == 2: return [x[0] + x[1], x[0] - x[1]]
    if n not in TWIDDLES: TWIDDLES[n] = [complex(math.cos(2 * math.pi * k / n), -math.sin(2 * math.pi * k / n)) for k in range(n // 2)]
    even, odd = fft(x[::2]), fft(x[1::2])
    odd = [t * o for t, o in zip(TWIDDLES[n], odd)]
    return [e + o for e, o in zip(even, odd)] + [e - o for e, o in zip(even, odd)]

def spectrum_of(s):
    """Amplitude of each frequency in s (a power of 2 samples), from 0 to half the rate."""
    n = len(s)
    if n not in WINDOWS: WINDOWS[n] = [0.5 - 0.5 * math.cos(2 * math.pi * k / n) for k in range(n)]
    return [abs(z) * 4 / n for z in fft([v * w for v, w in zip(s, WINDOWS[n])])[:n // 2]]

def spread(m, w):
    """The frequencies up to 16 kHz, evenly over w columns."""
    k = int(len(m) * 16000 / (RATE / 2))
    return [max(m[x * k // w:max(x * k // w + 1, (x + 1) * k // w)]) for x in range(w)]

def decibels(v, low=70): return max(0.0, min(1.0, 1 + 20 * math.log10(v + 1e-9) / low))

def bars(c, values):
    """values: 0 to 1, one for each column of dots."""
    for x, v in enumerate(values):
        h = min(c.h, int(v * c.h))
        if h > 0: c.column(x, c.h - h, c.h - 1)


def mirrored(c, values):
    """The same, up and down from the middle (like the envelope)."""
    mid = c.h / 2
    for x, v in enumerate(values): c.column(x, mid - min(1.0, v) * mid, mid + min(1.0, v) * mid)



def db_spectrum(c, a): mirrored(c, [decibels(v) for v in spread(spectrum_of(a.mono(2048)), c.w)])

def spectrogram(c, a):
    hist = STATE.setdefault("hist", collections.deque(maxlen=c.w)); k = STATE["k"] = STATE.get("k", 0) + 1
    m = spread(spectrum_of(a.mono(1024)), c.h); col = []
    for r in range(c.rows):
        n = 0
        for j in range(4):
            y = r * 4 + j
            if decibels(m[c.h - 1 - y], 60) > (BAYER[y & 3][k & 3] + 0.5) / 16: n |= 1 << j
        col.append(n)
    hist.append(col)
    for i, col in enumerate(hist):
        x = c.w - len(hist) + i; nib = NIB[x & 1]
        for r, n in enumerate(col):
            if n: c.c[r][x >> 1] |= nib[n]

def short_waveform(c, a):                          # starts where the wave goes up through 0, so it stands still
    s = a.mono(4096); mid = c.h / 2
    i = next((i for i in range(1, 3000) if s[i - 1] < 0 <= s[i]), 1)
    c.path((x, mid - s[i + x * 1024 // c.w] * mid * 0.9) for x in range(c.w))

def extremes(c, a):
    l, r = a.last(RATE); n = len(l)
    for x in range(c.w):
        i, j = x * n // c.w, (x + 1) * n // c.w
        yield x, min(min(l[i:j]), min(r[i:j])) * a.gain, max(max(l[i:j]), max(r[i:j])) * a.gain

def long_waveform(c, a):
    mid = c.h / 2
    for x, lo, hi in extremes(c, a): c.column(x, mid - hi * mid * 0.9, mid - lo * mid * 0.9)

def envelope(c, a):
    mid = c.h / 2; e = [max(hi, -lo) for _, lo, hi in extremes(c, a)]
    for x in range(c.w):
        near = e[max(0, x - 4):x + 5]; v = sum(near) / len(near) * mid * 0.9
        c.column(x, mid - v, mid + v)

def oscilloscope(c, a):                            # left against right
    l, r = a.last(1024); k = min(c.w, c.h) / 2 * 0.95 * a.gain
    c.path((c.w / 2 + x * k, c.h / 2 - y * k) for x, y in zip(l, r))

def vectorscope(c, a):                             # up: the same on both sides, sideways: only on that side
    l, r = a.last(2048); k = min(c.w / 2, c.h) * 0.5 * a.gain
    for x, y in zip(l, r): c.dot(c.w / 2 + (y - x) * k, c.h - 1 - abs(x + y) * k)

def polar(c, a):
    s = a.mono(1024); k = min(c.w, c.h) / 2; n = len(s); turn = 2 * math.pi / n
    at = lambda i: (c.w / 2 + math.cos(i * turn) * (0.5 + 0.45 * s[i % n]) * k, c.h / 2 - math.sin(i * turn) * (0.5 + 0.45 * s[i % n]) * k)
    c.path(at(i) for i in range(n + 1))

def stereo_polar(c, a):                            # left half: left side, right half: right side
    k = min(c.w, c.h) / 2
    for s, side in zip(a.last(1024), (-1, 1)):
        n = len(s); r = [(0.5 + 0.45 * v * a.gain) * k for v in s]
        c.path((c.w / 2 + side * math.sin(math.pi * i / n) * r[i], c.h / 2 - math.cos(math.pi * i / n) * r[i]) for i in range(n))

def recurrence(c, a):                              # a dot where the sound is about the same at two moments
    if a.silent: return
    n = min(c.w, c.h, 160); s = a.mono(n * 4)[::4]; x0, y0 = (c.w - n) // 2, (c.h - n) // 2
    for i, v in enumerate(s):
        for j, u in enumerate(s):
            if -0.06 < v - u < 0.06: c.dot(x0 + i, y0 + j)

def poincare(c, a):                                # each value against the next
    s = a.mono(6144)[::4]; k = min(c.w, c.h) / 2 * 0.95
    for v, u in zip(s, s[1:]): c.dot(c.w / 2 + v * k, c.h / 2 - u * k)

def delay_embedding(c, a):                         # the sound against itself a moment later
    s = a.mono(1200); k = min(c.w, c.h) / 2 * 0.95
    c.path((c.w / 2 + v * k, c.h / 2 - u * k) for v, u in zip(s, s[40:]))

def histogram(c, a):                               # how often each loudness comes up
    if a.silent: return                              # (else all of it is 0: one full bar in the middle)
    n = max(1, c.w // 4); count = [0] * n
    for v in a.mono(4096): count[max(0, min(n - 1, int((v + 1) / 2 * n)))] += 1
    top = max(count)
    bars(c, [count[min(n - 1, x // 4)] / top if x % 4 < 3 else 0 for x in range(c.w)])

def chladni(c, a):                                 # sand on a plate that swings with the loudest frequency
    if a.silent: return
    m = spectrum_of(a.mono(2048)); k = max(range(2, 400), key=m.__getitem__)
    p = 2 + int(math.sqrt(k * RATE / 2048) / 6); q = 1 + p // 2 + k % 2
    if p == q: q += 1
    n = min(c.w, c.h, 160); x0, y0 = (c.w - n) // 2, (c.h - n) // 2
    cp, cq = ([math.cos(f * math.pi * i / n) for i in range(n)] for f in (p, q))
    for i in range(n):
        for j in range(n):
            if -0.12 < cp[i] * cq[j] - cq[i] * cp[j] < 0.12: c.dot(x0 + i, y0 + j)


MODES = [("cava", None), ("spectrum (dB)", db_spectrum), ("spectrogram", spectrogram), ("short waveform", short_waveform), ("long waveform", long_waveform), ("envelope", envelope),
         ("oscilloscope", oscilloscope), ("vectorscope", vectorscope), ("polar oscilloscope", polar),
         ("stereo polar oscilloscope", stereo_polar), ("recurrence plot", recurrence), ("Poincaré plot", poincare),
         ("delay embedding", delay_embedding), ("histogram", histogram), ("Chladni plate", chladni)]
GROUPS = [("Spectrum", 0, 3), ("Waveform", 3, 6), ("Oscilloscope", 6, 10), ("Plots", 10, 15)]      # the menu: name, modes from, to

def colors():
    """The bar colors of cava's config, bottom to top."""
    try: text = open(CAVA or os.path.join(CONFIG, "cava", "config"), encoding="utf-8").read()
    except (OSError, UnicodeDecodeError): text = ""
    found = re.findall(r"^\s*gradient_color_\d\s*=\s*'#([0-9A-Fa-f]{6})'", text, re.M) or ["5ef1ff", "bd5eff", "ff5ef1"]
    return [tuple(int(f[i:i + 2], 16) for i in (0, 2, 4)) for f in found]

def color(grad, r, rows):
    at = (rows - 1 - r) / max(1, rows - 1) * (len(grad) - 1); i = min(int(at), len(grad) - 1); j = min(i + 1, len(grad) - 1)
    return "\x1b[38;2;%d;%d;%dm" % tuple(round(x + (y - x) * (at - i)) for x, y in zip(grad[i], grad[j]))

def setting(path):
    """A settings file (music-viz's colors, or a theme) as a dict."""
    try:
        with open(path, encoding="utf-8") as f: lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError): return {}
    return {k.strip(): v.strip() for k, _, v in (l.partition("=") for l in lines if "=" in l and not l.lstrip().startswith("#"))}

seen = [None]
def retheme():
    """Takes on the colors of a theme picked while the panel runs. True if they changed since the last time."""
    global DIM, MAIN, UL
    try: at = os.stat(COLORS).st_mtime_ns
    except OSError: return False
    if at == seen[0]: return False
    first, seen[0] = seen[0] is None, at; new = setting(COLORS)
    DIM, MAIN = (f"\x1b[38;2;{new.get(k) or v}m" for k, v in (("MUSICVIZ_DIM", "120;120;140"), ("MUSICVIZ_MAIN", "255;94;241")))
    UL = "\x1b[4m\x1b[58:2::" + (new.get("MUSICVIZ_ACCENT") or "94;241;255").replace(";", ":") + "m"
    GRAD[:] = colors()
    return not first

def themes():
    """The themes: [(name, description, colors)], yours replacing built-in ones of the same name."""
    found = {}
    for d in reversed(THEMES):
        try: names = sorted(f for f in os.listdir(d) if f.endswith(".theme"))
        except OSError: continue
        for f in names:
            path = os.path.join(d, f)
            try:
                with open(path, encoding="utf-8") as h: first = h.readline().strip()
            except (OSError, UnicodeDecodeError): continue
            desc = first.lstrip("#").strip() if first.startswith("#") else ""
            found[f[:-6]] = (desc.split(": ", 1)[-1], setting(path))
    return [(n, *found[n]) for n in sorted(found)]

def swatch(t):
    """A theme's colors, as a little panel: its background, title and artist colors, then its bars rising."""
    hexes = lambda v: re.findall(r"#([0-9A-Fa-f]{6})", v or "")
    rgb = lambda h: ";".join(str(int(h[i:i + 2], 16)) for i in (0, 2, 4))
    bg = (hexes(t.get("background")) or ["202020"])[0]
    main, accent = ((hexes(t.get(k)) or [v])[0] for k, v in (("main_color", "ff5ef1"), ("accent_color", "5ef1ff")))
    bars = hexes(t.get("bar_colors")) or ["5ef1ff", "5ea1ff", "8a6bff", "bd5eff", "ff5ef1", "ff5e8a"]
    out = f"\x1b[48;2;{rgb(bg)}m \x1b[38;2;{rgb(main)}m\u2588\x1b[38;2;{rgb(accent)}m\u2588 "
    out += "".join(f"\x1b[38;2;{rgb(h)}m{c}" for h, c in zip(bars, "\u2582\u2583\u2584\u2585\u2586\u2587"))
    return out + " \x1b[0m"
SWATCH = 11                        # its width

def write(text): sys.stdout.buffer.write(text.encode()); sys.stdout.buffer.flush()

def ready():
    tty.setcbreak(0); write("\x1b[?1003h\x1b[?1016h\x1b[?25l\x1b[0m\x1b[2J")

def listen():
    """Opens the socket for the keys pressed in the panel above."""
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM); s.setblocking(False)
        try: os.unlink(SOCKET)
        except FileNotFoundError: pass
        s.bind(SOCKET); INPUTS.append(s)
    except OSError: pass

def events(wait):
    """Mouse events within wait seconds: (button, column, row, pressed); keys: (name, 0, 0, True)."""
    out = []
    for i in select.select(INPUTS, [], [], max(0.0, wait))[0]:
        if i == 0:
            data = os.read(0, 4096)
            if not data: sys.exit(0)
        else:
            try: data = i.recv(256)
            except OSError: continue
        if MOUSE.search(data): w, h = cellsize()
        out += [(int(b), int(int(px) // w) + 1, int(int(py) // h) + 1, k == b"M") for b, px, py, k in MOUSE.findall(data)]
        out += [(KEYS[k], 0, 0, True) for k in KEY.findall(data)]
        if data in (b"\r", b"\n"): out.append(("enter", 0, 0, True))
        if data == b" ": pause()
        if data in (b"\t", b"\x1b[Z") and os.environ.get("KITTY_LISTEN_ON"):      # Tab, Shift+Tab: the other open tab
            subprocess.Popen(["kitten", "@", "--to", os.environ["KITTY_LISTEN_ON"], "action", "next_tab" if data == b"\t" else "previous_tab"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if data == b"\x1b": out.append(("escape", 0, 0, True))
    return out

def cellsize():
    """Pixels across and down a cell: the mouse is reported in pixels."""
    rows, cols, w, h = struct.unpack("HHHH", fcntl.ioctl(1, termios.TIOCGWINSZ, b"\0" * 8))
    return (w / cols, h / rows) if w and h and cols and rows else (10.0, 20.0)      # (as panel-mouse.py)

HOVER = [None, None]                                   # what the mouse is on, and what the bar was drawn with
SHAPE = [""]
def pointer(on):
    """The hand over what can be clicked, else kitty's own pointer."""
    shape = "pointer" if on else ""
    if shape != SHAPE[0]: SHAPE[0] = shape; write(f"\x1b]22;{shape}\x1b\\")

def spot(x, y):
    """What can be clicked at column x, row y: a top icon's link, or "left", "right", "name" or "themes" in the bar."""
    cols, rows = os.get_terminal_size(1); left, right, m, t = bar_at(cols)
    if y == 1: return ICONS.get(x)
    if y != rows: return None
    if abs(x - left) <= 1: return "left"
    if abs(x - right) <= 1: return "right"
    if m <= x < m + NAME: return "name"
    if os.environ.get("MUSICVIZ_LAUNCHER") and t < cols and abs(x - t) <= 1: return "themes"

def hovered():
    """True when the mouse went onto something else since the bar was drawn."""
    return HOVER[0] != HOVER[1]

def under(what, text):
    """text underlined when the mouse is on what."""
    return f"{UL}{text}{NOUL}" if what is not None and HOVER[0] == what else text

def bar_at(cols):
    """Columns of the bar's left arrow, right arrow and the name between them (its first; clicking it opens the
    menu), and of the themes button."""
    a = max(1, (cols - NAME - 6) // 2 + 1)
    return a, a + NAME + 5, a + 3, a + NAME + 9

def state(name):
    """The first line of a file nowplaying.sh or musicviz-url.sh keeps."""
    try: return open(os.path.join(RUNDIR, "music-viz-panel" + EXTRA, name), encoding="utf-8").read().split("\n")[0]
    except (OSError, UnicodeDecodeError): return ""

def view(what): ask("view/" + what)

ICONS = {}                                             # column of each top icon shown here -> what it asks for
def icons():
    """In the visualizer-only view, the panel's top-right icons (show the player, pop out or put back, settings,
    close), drawn here where they are in the panel: nowplaying.sh keeps that row (row1), with their links."""
    gone = "".join(f"\x1b[1;{x}H " for x in ICONS)   # (back to both: blank where they were, once)
    ICONS.clear()
    if state("view") != "visualizer": return gone
    try:
        row = open(os.path.join(RUNDIR, "music-viz-panel" + EXTRA, "row1"), encoding="utf-8").read()
        x = int(state("geom").split()[5])          # where nowplaying.sh prints its rows (TX)
    except (OSError, UnicodeDecodeError, ValueError, IndexError): return ""
    out, url, color = [], "", DIM
    for m in re.finditer(r"\x1b\]8;;([^\x1b]*)\x1b\\|(\x1b\[[0-9;:]*m)|(.)", row, re.S):
        if m.group(1) is not None: url = m.group(1)
        elif m.group(2): color = m.group(2) if m.group(2) not in ("\x1b[0m", "\x1b[39m") else DIM
        else:
            if m.group(3) not in " \n" and url.startswith("musicviz://"):      # with the space after it: kitty draws
                ICONS[x] = ICONS[x + 1] = url[11:]; out.append(f"\x1b[1;{x}H{color}" + (under(url[11:], m.group(3)) + " " if m.group(3) in NARROW else under(url[11:], m.group(3) + " ")))      # as wide as there
            x += 1
    return "".join(out) + "\x1b[0m"

icons_seen = [None]
def state_there(name): return os.path.exists(os.path.join(RUNDIR, "music-viz-panel" + EXTRA, name))

def mark(name, on):
    """Makes or removes one of those files (see musicviz-url.sh)."""
    path = os.path.join(RUNDIR, "music-viz-panel" + EXTRA, name)
    try:
        if on: open(path, "w").close()
        else: os.remove(path)
    except OSError: pass

def icons_moved():
    """True when the view or the panel's top row changed since the last call: the icons are drawn again at once."""
    def at(name):
        try: return os.stat(os.path.join(RUNDIR, "music-viz-panel" + EXTRA, name)).st_mtime_ns
        except OSError: return None
    now = tuple(at(n) for n in ("view", "row1", "geom"))
    if now == icons_seen[0]: return False
    icons_seen[0] = now; return True

def pause():
    player = state("now") or state("last")      # last: nothing playing
    if player: ask(f"ctl/{player}?cmd=play-pause")

def ask(what):
    try: subprocess.Popen([OPENER, "musicviz://" + what], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError: pass

def bar(i):
    """The bar in the last row, for mode i."""
    cols, rows = os.get_terminal_size(1); a, b, m, t = bar_at(cols); HOVER[1] = HOVER[0]
    more = f"\x1b[{rows};{t}H{MAIN}" + under("themes", "\uf1fc ") if os.environ.get("MUSICVIZ_LAUNCHER") and t < cols else ""
    name = MODES[i][0]; pad = (NAME - len(name)) // 2      # (each icon with the space after it: kitty draws it that wide)
    return (f"\x1b[{rows};1H\x1b[0m\x1b[K{DIM}\x1b[{rows};{a}H" + under("left", "\uf053") + f"  {MAIN}"
            f"\x1b[{rows};{m + pad}H" + under("name", name) +
            f"\x1b[{rows};{b}H{DIM}" + under("right", "\uf054") + f" {more}\x1b[0m") + icons()

def chosen(wait):
    """What the mouse or a key asks for within wait seconds: 1 or -1 to cycle, "up" or "down" (next group, the one
    before), "menu", "themes", or 0."""
    for b, x, y, pressed in events(wait):
        if isinstance(b, int) and b & (32 | 256):      # moved (a button held or not), or left the pane
            HOVER[0] = None if b & 256 else spot(x, y); pointer(HOVER[0] is not None); continue
        if not pressed: continue
        if b == "enter":
            if state("view") == "player": view("player")      # hidden: it comes back
            return "menu"
        if b in ("up", "down"): return b
        if b == "right": return 1            # (not scrolling: a trackpad does that too easily)
        if b == "left": return -1
        if b not in (0, 2): continue
        cols, rows = os.get_terminal_size(1); left, right, m, t = bar_at(cols)
        if y == 1 and b == 0 and x in ICONS: ask(ICONS[x]); continue      # the panel's top icons, in this view
        if y < rows or b != 0: continue      # (clicking the visualizer itself does nothing)
        if abs(x - left) <= 1: return -1
        if abs(x - right) <= 1: return 1
        if m <= x < m + NAME: return "menu"           # the name: the menu
        if os.environ.get("MUSICVIZ_LAUNCHER") and t < cols and abs(x - t) <= 1: return "themes"
    return 0

def regroup(i, key):
    """The first mode of the group after mode i's ("up"), or of the one before ("down")."""
    n = next(n for n, (_, a, b) in enumerate(GROUPS) if a <= i < b)
    return GROUPS[(n + (1 if key == "up" else -1)) % len(GROUPS)][1]

def layout(cols, rows):
    """The menu: (column, row, text, mode or None for a heading)."""
    wide = [max([len(name)] + [len(MODES[k][0]) for k in range(a, b)]) + 2 for name, a, b in GROUPS]
    total = sum(wide) + 4 * (len(GROUPS) - 1); items = []
    if total <= cols and rows >= 8:
        x, top = (cols - total) // 2 + 1, max(1, (rows - 8) // 2 + 1)
        for (name, a, b), w in zip(GROUPS, wide):
            items.append((x + 2, top, name, None))                        # over its column, in line with the names
            items.append((x + 2, top + 1, "\u2500" * (w - 2), None))      # and a rule under it, as wide as the column
            items += [(x, top + 2 + k - a, MODES[k][0], k) for k in range(a, b)]
            x += w + 4
    else:                                              # no room for the groups: one list, in columns
        w = max(len(m[0]) for m in MODES) + 4; n = max(1, min(cols // w, len(MODES))); high = -(-len(MODES) // n)
        x, top = max(1, (cols - n * w) // 2 + 1), max(1, (rows - high) // 2 + 1)
        items = [(x + k // high * w, top + k % high, m[0], k) for k, m in enumerate(MODES) if top + k % high <= rows]
    return items

def move(items, k, key):
    """The mode an arrow key goes to from mode k in the menu."""
    spots = {m: (x, y) for x, y, _, m in items if m is not None}
    if k not in spots: return next(iter(spots), k)
    x, y = spots[k]
    if key in ("up", "down"):
        column = sorted((b, m) for m, (a, b) in spots.items() if a == x); n = column.index((y, k))
        return column[(n + (1 if key == "down" else -1)) % len(column)][1]
    xs = sorted({a for a, _ in spots.values()}); to = xs[(xs.index(x) + (1 if key == "right" else -1)) % len(xs)]
    return min((abs(b - y), m) for m, (a, b) in spots.items() if a == to)[1]

def paint(items, i, hover, extra=lambda k: ""):
    """Draws a menu: its headings, and its items with i marked and the one under the mouse underlined."""
    out = ["\x1b[?2026h\x1b[0m\x1b[2J"]
    for x, y, text, k in items:
        if k is None: out.append(f"\x1b[{y};{x}H{DIM}\x1b[1m{text}\x1b[0m"); continue
        mark = "\u25cf " if k == i else "  "
        out.append(f"\x1b[{y};{x}H{MAIN if k in (i, hover) else ''}{mark}" + ("\x1b[4m" if k == hover else "")
                   + f"{text.rstrip()}\x1b[0m" + extra(k))
    write("".join(out) + "\x1b[?2026l")

BACK = "Back"      # in the middle under a menu: back to the visualizer, as Escape and a right click do

def menu(i, place=layout, draw_with=paint):
    """Lets the user pick a mode, with the mouse or the arrow keys and Enter (or go back: BACK, Escape, right click)."""
    size, hover = None, i; write("\x1b[?1003h"); draw = True; back = None; on_back = False
    while True:
        new = os.get_terminal_size(1)
        if new != size:
            size, draw = new, True; items = place(*size)
            low = max(y for _, y, _, _ in items); y = min(low + 2, size[1])      # (two rows below it, or the last one)
            back = ((size[0] - len(BACK)) // 2 + 1, y) if y > low else None
        if draw:
            draw_with(items, i, hover); draw = False
            if back: write(f"\x1b[{back[1]};{back[0]}H" + (MAIN + UL + BACK + NOUL if on_back else DIM + BACK) + "\x1b[0m")
        for b, x, y, pressed in events(0.5):
            if b == "enter":
                if state("view") == "player": view("player"); continue
                return i if hover is None else hover
            if b == "escape": return i
            if b in KEYS.values(): hover, draw = move(items, i if hover is None else hover, b), True; continue
            if isinstance(b, str): continue
            if pressed and b == 2: return i
            was, on_back = on_back, bool(back) and y == back[1] and back[0] <= x < back[0] + len(BACK) and not b & 256
            if on_back != was: draw = True
            if on_back and pressed and b == 0: pointer(False); return i
            at = next((k for cx, cy, text, k in items if k is not None and cy == y and cx <= x < cx + len(text) + 2), None)
            pointer((on_back or at is not None) and not b & 256)
            if at is None:
                if hover is not None: hover, draw = None, True
                continue
            if at != hover: hover, draw = at, True
            if pressed and b == 0: return at

def theme_menu():
    """The themes, to pick one with the mouse or the arrow keys and Enter. music-viz then switches the panel to it."""
    found = themes()
    if not found: return
    now = setting(COLORS).get("MUSICVIZ_THEME", "default")
    i = next((k for k, t in enumerate(found) if t[0] == now), None)
    wide = max(len(t[0]) for t in found) + 2
    def place(cols, rows):
        desc = max(len(t[1]) for t in found); full = wide + SWATCH + 2 + desc
        if len(found) + 2 <= rows and full + 2 <= cols:          # a list, with what each one is
            x, top = (cols - full - 2) // 2 + 1, max(1, (rows - len(found) - 2) // 2 + 1)
            return [(x + 2, top, "Themes", None)] + [(x, top + 2 + k, f"{t[0]:<{wide + SWATCH}}", k) for k, t in enumerate(found)]
        w = wide + SWATCH + 4; n = max(1, min(cols // w, len(found))); high = -(-len(found) // n)
        x, top = max(1, (cols - n * w) // 2 + 1), max(1, (rows - high) // 2 + 1)
        return [(x + k // high * w, top + k % high, f"{t[0]:<{wide + SWATCH}}", k) for k, t in enumerate(found) if top + k % high <= rows]
    def draw_with(items, i, hover):
        lines = any(k is None for *_, k in items)
        paint(items, i, hover, lambda k: f"\x1b[{next(y for _, y, _, j in items if j == k)};"
              f"{next(x for x, _, _, j in items if j == k) + 2 + wide}H" + swatch(found[k][2]) + (f"  {DIM}{found[k][1]}\x1b[0m" if lines else ""))
    k = menu(i, place, draw_with)
    if k is not None and k != i: ask("theme/" + found[k][0])

REGION = re.compile(rb"\x1b\[(\d*)(?:;(\d*))?r")         # cava's scroll region (ncurses scrolls the bars in it)

def place(a, new, top):
    """Sizes cava's terminal to the pane, less the bar's row and the top row when the icons are there (top = 1).
    Then cava stays below them: origin mode counts its rows from the second, and its scroll region is moved down
    a row (see lower), or ncurses' scrolling would carry the icons down with the bars."""
    fcntl.ioctl(a, termios.TIOCSWINSZ, struct.pack("HHHH", max(1, new[1] - 1 - top), new[0], 0, 0))
    write(f"\x1b[{1 + top};{max(2, new[1] - 1)}r\x1b[?6{'h' if top else 'l'}")

def lower(data, top, rows):
    """cava's output, its scroll region a row lower when it's below the icons (rows: how many it has)."""
    if not top: return data
    return REGION.sub(lambda m: b"\x1b[%d;%dr" % (int(m.group(1) or 1) + top, int(m.group(2) or rows) + top), data)

def over(text):
    """Drawn where it says on the whole pane (not in cava's rows), and back to where cava was."""
    return "\x1b7\x1b[?6l" + text + "\x1b8"

SETTLE = 0.1      # seconds a new size of the pane has to last before cava takes it on
RISE = 0.25       # and how long its bars then get to come up, out of sight

def cava(i):
    """Runs cava until the mouse asks for something. It draws on a terminal of its own, a row shorter than the
    pane: what it draws is passed on, which leaves the last row for the bar (and the first for the top icons, in
    the visualizer-only view)."""
    a, b = pty.openpty(); p = size = None; left = b""
    try: mode = termios.tcgetattr(1)      # its own terminal doesn't turn \n into \r\n, so ncurses moves down with it:
    except termios.error: mode = None     # this one mustn't either (macOS)
    else:
        raw = list(mode); raw[1] &= ~termios.ONLCR; termios.tcsetattr(1, termios.TCSADRAIN, raw)
    try:
        try:
            new = os.get_terminal_size(1); top = int(state("view") == "visualizer"); place(a, new, top); size = (new, top)
            p = subprocess.Popen(["cava"] + (["-p", CAVA] if CAVA else []), stdin=b, stdout=b, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError: return 1
        finally: os.close(b)
        drawn = 0.0; since = 0.0; want, moved = None, 0.0
        mark("cava-on", True)
        ahead, aim, held, began, seen = None, "", bytearray(), 0.0, 0.0      # the size and view it's about to have; cava's drawing for them
        rising, until = None, 0.0      # after a resize: its drawing, held until the bars are up
        while True:
            got = select.select([a] + INPUTS, [], [], 0.005 if ahead else 0.03 if left or want else 0.2 if state("view") else 0.5)[0]
            if any(k in got for k in INPUTS):
                step = chosen(0)
                if step: return step
            # a resize starts cava over, bars from nothing. Hidden behind the player alone, it keeps its size, so it goes
            # on when both are shown again; and it takes one only once things settle (back to both views, the view and
            # then the layout change, one after the other: not two)
            new = os.get_terminal_size(1); v = state("view"); top = int(v == "visualizer")
            if not state_there("cava-on"): mark("cava-on", True)      # (nowplaying.sh empties that folder as it starts)
            asked = state("ahead-cava").split()
            if not ahead and asked and size and asked[0].isdigit() and not state_there("ahead-cava-done"):
                t = int(asked[1:] == ["visualizer"])      # the size it has already (hidden behind the player alone): as it is,
                if (new.columns, int(asked[0]) - t) == (size[0].columns, size[0].lines - size[1]): mark("ahead-cava-done", True); asked = []
            if not ahead and asked and size and asked[0].isdigit() and not state_there("ahead-cava-done"):
                # the view is about to change: cava takes the new size now, out of sight, and what it draws is kept to be
                # shown the moment the pane has it. So its bars are never where the old size had them, nor start over in view
                ahead, aim = os.terminal_size((new.columns, int(asked[0]))), (asked + [""])[1]
                held, began, seen, want = bytearray(), time.monotonic(), 0.0, None
                fcntl.ioctl(a, termios.TIOCSWINSZ, struct.pack("HHHH", max(1, ahead.lines - 1 - (aim == "visualizer")), ahead.columns, 0, 0))
                p.send_signal(signal.SIGWINCH)
            if ahead:
                if a in got:
                    try: data = os.read(a, 65536)
                    except OSError: data = b""
                    if not data: return 0
                    held += data
                late = time.monotonic() - began
                if late > 0.25: mark("ahead-cava-done", True)      # (the bars have had time to rise)
                switched = late > 0.25 and v == aim
                if switched and not seen: seen = time.monotonic()
                if switched and new == ahead:
                    t = int(aim == "visualizer")
                    held = left + bytes(held); cut = CUT.search(held); left = held[cut.start():] if cut else b""
                    size, ahead = (new, t), None; write("\x1b[?2026h\x1b[2J"); place(a, new, t)
                    sys.stdout.buffer.write(lower(held[:cut.start()] if cut else held, t, new.lines - 1 - t)); sys.stdout.buffer.flush()
                    write(over(bar(i)) + "\x1b[?2026l"); drawn = time.monotonic()
                    mark("ahead-cava", False); mark("ahead-cava-done", False)
                elif late > 1.5 or seen and time.monotonic() - seen > 0.2:      # not the size that was expected: as any resize
                    ahead, size, left = None, None, b""; mark("ahead-cava", False); mark("ahead-cava-done", False)
                continue
            if v == "player" or (new, top) == size: want = None
            elif want != (new, top):
                # what's there was drawn for the old size, and what cava draws until it has the new one would land all
                # over: cleared, and nothing of it shown
                want, moved, rising, left = (new, top), time.monotonic(), None, b""; write("\x1b[?2026h\x1b[0m\x1b[2J\x1b[?2026l")
            elif time.monotonic() - moved >= SETTLE:
                size, want = want, None; place(a, new, top)
                p.send_signal(signal.SIGWINCH); drawn = 0.0
                rising, until = bytearray(), time.monotonic() + RISE
            data = b""
            if a in got:
                try: data = os.read(a, 65536)
                except OSError: data = b""
                if not data: time.sleep(2); return 0         # it ended: start it again
                while select.select([a], [], [], 0)[0]:      # all there is: macOS passes it on 1024 bytes at a time
                    try: more = os.read(a, 65536)
                    except OSError: break
                    if not more: break
                    data += more
            if want: continue                            # (for the old size)
            if rising is not None:
                rising += data
                if time.monotonic() < until: continue
                data, rising = bytes(rising), None; since = time.monotonic()      # the bars are up: shown all at once
            if not left: since = time.monotonic()
            data = left + data; end = data.rfind(FRAME)      # only whole frames: each ends with ncurses' reset
            if end >= 0: end += len(FRAME)
            elif time.monotonic() - since > 0.05:            # not a frame (it started, or cleared): as it is
                cut = CUT.search(data); end = cut.start() if cut else len(data)
            else: end = 0
            data, left = data[:end], data[end:]
            out = lower(data, size[1], size[0][1] - 1 - size[1])      # (as cava was told: see want)
            if not left and (b"J" in data or b"?1049" in data or time.monotonic() - drawn > 1 or icons_moved() or hovered()):      # cleared, once a second, or the view changed
                if retheme(): return 0                       # again, with the new theme's colors
                out += over(bar(i)).encode(); drawn = time.monotonic()
            if out: sys.stdout.buffer.write(b"\x1b[?2026h" + out + b"\x1b[?2026l"); sys.stdout.buffer.flush()      # shown all at once
    finally:
        mark("cava-on", False); mark("ahead-cava", False); mark("ahead-cava-done", False)
        if p and p.poll() is None:
            p.terminate(); end = time.monotonic() + 1
            while p.poll() is None and time.monotonic() < end:      # it may still have something to draw
                if select.select([a], [], [], 0.05)[0]:
                    try: os.read(a, 65536)
                    except OSError: time.sleep(0.02)
            if p.poll() is None: p.kill()
            p.wait()
        os.close(a); write("\x1b[?1049l\x1b[?6l\x1b[r\x1b[?1l\x1b>\x1b(B\x1b[0m")      # what cava would have put back
        if mode: termios.tcsetattr(1, termios.TCSADRAIN, mode)

def show(i, audio):
    """Draws mode i until the mouse asks for something. None: it failed."""
    STATE.clear(); size, draw = None, MODES[i][1]
    while True:
        t = time.monotonic(); new = os.get_terminal_size(1)
        wipe = ""
        if new != size: size = new; STATE.clear(); wipe = "\x1b[2J"      # (with the new frame, so it doesn't blink)
        cols, rows = size[0], max(1, size[1] - 1)      # the last row is the bar's
        try:
            c = Canvas(cols, rows); audio.level(); draw(c, audio)
        except Exception:
            traceback.print_exc(); sys.stderr.flush(); return None
        out = ["\x1b[?2026h" + wipe]
        retheme()
        for r, line in enumerate(c.c): out.append(f"\x1b[{r + 1};1H{color(GRAD, r, rows)}" + "".join([CHARS[n] for n in line]))
        write("".join(out) + bar(i) + "\x1b[?2026l")
        # the whole frame's time, even while the mouse moves (it's reported at every move): the spectrogram takes a
        # column a frame, and scrolled faster under a moving mouse. A click or a key still counts at once
        end = t + 1 / FPS
        while True:
            step = chosen(end - time.monotonic())
            if step: return step
            if time.monotonic() >= end: break

def main():
    os.makedirs(CACHE, exist_ok=True); saved = os.path.join(CACHE, "visualizer")
    sys.stderr = open(os.path.join(CACHE, "visualizer.log"), "a", encoding="utf-8")
    for s in (signal.SIGTERM, signal.SIGHUP): signal.signal(s, lambda *_: sys.exit(0))
    try: name = open(saved, encoding="utf-8").read().strip()
    except (OSError, UnicodeDecodeError): name = ""
    i = next((k for k, m in enumerate(MODES) if m[0] == name), 0)
    old, audio = termios.tcgetattr(0), Audio(); GRAD[:] = colors(); retheme()
    listen()
    try:
        while True:
            ready()
            if MODES[i][1]: audio.start(); step = show(i, audio)
            else: audio.stop(); step = cava(i)
            if step in ("themes", "menu"):      # (after it, the mouse is somewhere else: not on what opened it)
                if step == "themes": theme_menu()
                else: i = menu(i)
                HOVER[0] = None; pointer(False)
                if step == "themes": continue
            elif step in ("up", "down"): i = regroup(i, step)
            else: i = 0 if step is None else (i + step) % len(MODES)
            if step != 0:
                with open(saved, "w", encoding="utf-8") as f: f.write(MODES[i][0])
    except KeyboardInterrupt: pass
    finally:
        audio.stop()
        try: write("\x1b]22;\x1b\\\x1b[?1003l\x1b[?1016l\x1b[0m\x1b[?25h"); termios.tcsetattr(0, termios.TCSANOW, old)
        except (OSError, termios.error): pass      # terminal already closed

main()
