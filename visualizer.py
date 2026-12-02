#!/usr/bin/env python3
"""The visualizer under the panel. Left click: the next one, right click: the one before.
The first is cava. The others are live takes on the visualizers of LSaO (Linear Spectrum and Oscilloscope
Visualizer) by Aaron F. Bianchi, https://github.com/aaronfbianchi/LSaO-visualizer, drawn with braille dots.
They were written from its description: none of its code is used."""
import array, collections, math, os, pty, re, select, signal, subprocess, sys, termios, threading, time, traceback, tty
RATE, FPS = 44100, 30
KEEP = RATE * 4                    # bytes of sound kept: one second of 16 bit stereo
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "music-viz")
CONFIG = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
CAVA = os.environ.get("MUSICVIZ_CAVA", "")                 # cava's config; "" = its own
CLICK = re.compile(rb"\x1b\[<(\d+);\d+;\d+([Mm])")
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
    def read(self, run):
        while self.run == run:
            # the node.* properties: never another source (like a microphone)
            try: p = subprocess.Popen(["parec", "--format=s16le", f"--rate={RATE}", "--channels=2", "--latency-msec=20",
                     "--device=@DEFAULT_MONITOR@", "--stream-name=visualizer", "--property=node.dont-reconnect=true",
                     "--property=node.dont-fallback=true", "--property=node.dont-move=true"],
                     stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
            except OSError: return
            self.proc, left = p, b""
            while self.run == run:
                data = p.stdout.read(8192)
                if not data: break
                data = left + data; cut = len(data) // 4 * 4; data, left = data[:cut], data[cut:]
                with self.lock:
                    self.buf += data; del self.buf[:-KEEP]
            if p.poll() is None: p.terminate()
            p.wait(); time.sleep(1)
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


def linear_spectrum(c, a): bars(c, [v * 1.5 for v in spread(spectrum_of(a.mono(2048)), c.w)])

def db_spectrum(c, a): bars(c, [decibels(v) for v in spread(spectrum_of(a.mono(2048)), c.w)])

def spectral_balance(c, a):                        # up: louder on the left, down: on the right
    l, r = a.last(1024); mid = c.h // 2; g = a.gain
    l, r = spread(spectrum_of([v * g for v in l]), c.w), spread(spectrum_of([v * g for v in r]), c.w)
    for x in range(c.w): c.column(x, mid, mid - max(-mid, min(mid, int((l[x] - r[x]) * 4 * mid))))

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


MODES = [("cava", None), ("linear spectrum", linear_spectrum), ("spectrum (dB)", db_spectrum), ("spectral balance", spectral_balance),
         ("spectrogram", spectrogram), ("short waveform", short_waveform), ("long waveform", long_waveform), ("envelope", envelope),
         ("oscilloscope", oscilloscope), ("vectorscope", vectorscope), ("polar oscilloscope", polar),
         ("stereo polar oscilloscope", stereo_polar), ("recurrence plot", recurrence), ("Poincaré plot", poincare),
         ("delay embedding", delay_embedding), ("histogram", histogram), ("Chladni plate", chladni)]

def colors():
    """The bar colors of cava's config, bottom to top."""
    try: text = open(CAVA or os.path.join(CONFIG, "cava", "config"), encoding="utf-8").read()
    except (OSError, UnicodeDecodeError): text = ""
    found = re.findall(r"^\s*gradient_color_\d\s*=\s*'#([0-9A-Fa-f]{6})'", text, re.M) or ["5ef1ff", "bd5eff", "ff5ef1"]
    return [tuple(int(f[i:i + 2], 16) for i in (0, 2, 4)) for f in found]

def color(grad, r, rows):
    at = (rows - 1 - r) / max(1, rows - 1) * (len(grad) - 1); i = min(int(at), len(grad) - 1); j = min(i + 1, len(grad) - 1)
    return "\x1b[38;2;%d;%d;%dm" % tuple(round(x + (y - x) * (at - i)) for x, y in zip(grad[i], grad[j]))

def write(text): sys.stdout.buffer.write(text.encode()); sys.stdout.buffer.flush()

def ready():
    tty.setcbreak(0); write("\x1b[?1000h\x1b[?1006h\x1b[?25l\x1b[0m\x1b[2J")

def clicked(wait):
    """1 or -1 when the pane is clicked within wait seconds, else 0."""
    if not select.select([0], [], [], max(0.0, wait))[0]: return 0
    data = os.read(0, 4096)
    if not data: sys.exit(0)
    for b, kind in CLICK.findall(data):
        if kind == b"M" and b in (b"0", b"2"): return 1 if b == b"0" else -1
    return 0

def cava():
    """Runs cava until a click; it gets a terminal of its own to read from, so clicks stay here."""
    a, b = pty.openpty(); p = None
    try:
        try: p = subprocess.Popen(["cava"] + (["-p", CAVA] if CAVA else []), stdin=b)
        except OSError: return 1
        while True:
            step = clicked(0.5)
            if step: return step
            if p.poll() is not None: time.sleep(2); return 0
    finally:
        if p and p.poll() is None:
            p.terminate()
            try: p.wait(2)
            except subprocess.TimeoutExpired: p.kill(); p.wait()
        os.close(a); os.close(b)

def show(name, draw, audio, grad):
    """Draws until a click. None: it failed."""
    STATE.clear(); size, until = None, time.monotonic() + 2
    while True:
        t = time.monotonic(); new = os.get_terminal_size(1)
        if new != size: size = new; STATE.clear(); write("\x1b[2J")
        cols, rows = size
        try:
            c = Canvas(cols, rows); audio.level(); draw(c, audio)
        except Exception:
            traceback.print_exc(); sys.stderr.flush(); return None
        out = ["\x1b[?2026h"]
        for r, line in enumerate(c.c): out.append(f"\x1b[{r + 1};1H{color(grad, r, rows)}" + "".join([CHARS[n] for n in line]))
        if t < until: out.append(f"\x1b[{rows};{max(1, (cols - len(name)) // 2)}H\x1b[0m {name} ")
        write("".join(out) + "\x1b[0m\x1b[?2026l")
        step = clicked(t + 1 / FPS - time.monotonic())
        if step: return step

def main():
    os.makedirs(CACHE, exist_ok=True); saved = os.path.join(CACHE, "visualizer")
    sys.stderr = open(os.path.join(CACHE, "visualizer.log"), "a", encoding="utf-8")
    for s in (signal.SIGTERM, signal.SIGHUP): signal.signal(s, lambda *_: sys.exit(0))
    try: name = open(saved, encoding="utf-8").read().strip()
    except (OSError, UnicodeDecodeError): name = ""
    i = next((k for k, m in enumerate(MODES) if m[0] == name), 0)
    old, audio, grad = termios.tcgetattr(0), Audio(), colors()
    try:
        while True:
            ready(); name, draw = MODES[i]
            if draw: audio.start(); step = show(name, draw, audio, grad)
            else: audio.stop(); step = cava()
            i = 0 if step is None else (i + step) % len(MODES)
            if step != 0:
                with open(saved, "w", encoding="utf-8") as f: f.write(MODES[i][0])
    except KeyboardInterrupt: pass
    finally:
        audio.stop()
        try: write("\x1b[?1000l\x1b[?1006l\x1b[0m\x1b[?25h"); termios.tcsetattr(0, termios.TCSANOW, old)
        except (OSError, termios.error): pass      # terminal already closed

main()
