"""Turns the record of the now-playing panel into a turntable (used by panel-mouse.py).
Players can't play at other speeds, so the last KEEP seconds of the player's own audio stream are kept
in memory (never on disk). Grabbing the record pauses the player and plays that audio at the speed of
the hand, backwards too; letting go seeks the player to where the record was left.
Streams: what comes after the grab is unknown, so past that point the latest audio is mirrored.
Local files: the part after the grab is read from the file."""
import array, fcntl, json, math, os, re, socket, subprocess, threading, time
RATE, KEEP = 48000, 90
SPARE = 20                    # seconds of the song kept to scratch with when there's hardly any audio from before the grab
LEAST = 1                     # with fewer seconds than that (the panel has just started), ahh goes in front of them
TURN = 1.8                    # seconds of music per turn: 33 1/3 rpm
FRAME = 4                     # bytes per stereo sample pair (s16)
TAU, TOP = 0.03, 12.0         # how closely the sound follows the hand (s), fastest speed
GLIDE = 0.12                  # the same for the mouse wheel: each notch is a push that runs out
SPINUP = 0.35                 # seconds the record takes to get back up to speed
BACK, THROW = 1.3, 14.0       # a spinback: how long it takes (s), and the speed the record is thrown back at
DEV = dict(stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
FMT = ["--raw", "--format=s16le", f"--rate={RATE}", "--channels=2", "--client-name=music-viz"]
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "music-viz")

def out(*cmd):
    try: return subprocess.run(cmd, stdout=subprocess.PIPE, timeout=2, text=True, **DEV).stdout.strip()
    except (OSError, subprocess.TimeoutExpired): return ""

def streams(player, title):
    """[(index, percent, named)] of the streams the player may be playing title on, best first. A browser has one for each
    tab, and some (like SoundCloud's) stay open without a sound: those with the title in their name, else all of them."""
    n = player.split(".")[0].lower(); hits = []
    try: items = json.loads(out("pactl", "-f", "json", "list", "sink-inputs") or "[]")
    except ValueError: return []
    for i in items:
        pr = i.get("properties", {})
        if not any(n in str(pr.get(k, "")).lower() for k in ("application.name", "application.process.binary", "application.id", "node.name")): continue
        v = [c["value"] for c in i["volume"].values()]
        if i.get("corked"): continue
        named = len(title) > 2 and title.lower() in str(pr.get("media.name", "")).lower()
        hits.append((named, i["index"], round(max(v) * 100 / 65536) if v else 100))
    hits.sort(reverse=True)                           # newest first
    return [(i, v, named) for named, i, v in hits if named or not hits[0][0]]

def ahh():
    """Something to scratch while nothing plays, or nothing was heard yet: two sung "ah"s, made up. Like the audio
    that's kept: 16 bit stereo."""
    n, o, phase = int(0.9 * RATE), array.array("h"), 0.0
    poles = [(2 * 0.995 * math.cos(2 * math.pi * f / RATE), -0.995 ** 2, g) for f, g in ((730, 1.0), (1090, 0.6), (2440, 0.25))]
    y = [[0.0, 0.0] for _ in poles]; out_ = []
    for i in range(n):
        t = i / n; phase = (phase + (190 - 50 * t) / RATE) % 1; x = phase * 2 - 1; v = 0.0
        for k, (a, b, g) in enumerate(poles):
            new = x + a * y[k][0] + b * y[k][1]; y[k][1] = y[k][0]; y[k][0] = new; v += g * new
        out_.append(v * min(1.0, t * 30) * (1 - t) ** 0.7)
    top = max(map(abs, out_))
    for v in out_ * 2: o.extend((int(v / top * 22000),) * 2)
    return o

class Deck:
    sample = None                                     # see ahh
    def __init__(self, run):
        self.run, self.lock = run, threading.RLock()
        self.hist, self.zeros = bytearray(), 0        # audio heard so far, newest last; silence not yet added
        self.spare, self.filler = b"", 0              # see forget; how much is in front of the song's audio in the hand
        self.made = 0                                 # how much of that isn't even of the song (ahh)
        self.key, self.pos, self.at, self.rec, self.level = None, 0.0, 0.0, None, 100
        self.held = self.busy = False                 # record in hand; player not back yet
        self.on, self.sound, self.looked = None, 0.0, 0.0      # index of the stream listened to, its last sound; last look at them all
        self.top, self.resumed, self.told, self.pausing = TOP, 0.0, None, None        # fastest speed now; when the player was last told to play; that it pauses
        self.since = self.leak = 0.0; self.hushed = None       # when grabbed; last sound the player made since; stream muted for it
        self.throw, self.thrown = [], 0.0             # speeds of the spinback still to come; their sum at the start
        self.quiet = 0.0                              # after a scratch, the saved position is old for a moment
        threading.Thread(target=self.listen, daemon=True).start()

    def now(self):
        """What nowplaying.sh says is on: player, status, position, local path, title, record dir, since."""
        try: f = open(os.path.join(self.run, "now"), encoding="utf-8").read().split("\n")
        except (OSError, UnicodeDecodeError): f = []
        return f if len(f) >= 7 and f[0] else None

    # --- keeping what was heard
    def listen(self):
        idle = 0
        if Deck.sample is None: Deck.sample = ahh()   # (takes a moment)
        while True:
            time.sleep(0.5)
            if self.busy: self.sound = time.monotonic(); continue
            n = self.now(); on = bool(n) and n[1] == "Playing"
            idle = 0 if on else idle + 1
            if not on:
                self.sound = time.monotonic()         # (a pause isn't a silent stream)
                if idle > 20: self.stop()
                continue
            try: pos = float(n[2])
            except ValueError: pos = None
            t = time.monotonic(); key = (n[0], n[4])
            if key != self.key:
                with self.lock: self.hist.clear(); self.zeros = 0; self.spare = b""
                if self.key and self.key[0] != key[0]: self.stop()
                self.key, self.pos, self.at = key, pos or 0.0, t
            elif pos is not None and t > self.quiet:
                if abs(pos - self.pos) > 3 and (pos < self.pos - 3 or pos - self.pos > t - self.at + 3):    # seeked elsewhere
                    with self.lock: self.forget(); self.zeros = 0
                if pos != self.pos: self.pos, self.at = pos, t
            if not self.rec or self.rec.poll() is not None or t - self.looked > 2: self.follow(n[0], n[4], t)

    def follow(self, player, title, t):
        """Listens to the stream that's playing: changes over when it's another one's turn, or this one stays silent."""
        self.looked = t; found = streams(player, title); ids = [i for i, *_ in found]
        if not found: return
        alive = bool(self.rec) and self.rec.poll() is None; live = alive and self.on in ids
        heard = t - self.sound < 2
        if live and (len(ids) == 1 or heard): return
        if alive and not live and heard and not found[0][2]: return      # just paused for a moment
        s = found[(ids.index(self.on) + 1) % len(ids)] if live else found[0]
        if alive:                                     # what was heard is of another tab
            with self.lock: self.hist.clear(); self.zeros = 0; self.spare = b""
        self.stop(); self.start(s)

    def forget(self, size=0):
        """Drops what was heard after that many bytes: the song goes on from elsewhere. It's kept as something to scratch with."""
        if len(self.hist) >= len(self.spare): self.spare = bytes(self.hist[-SPARE * RATE * FRAME:])
        del self.hist[size:]

    def start(self, s):
        self.on, self.level, _ = s; self.sound = time.monotonic()
        # the node.* properties: follow this stream only, never another source (like a microphone)
        try: self.rec = subprocess.Popen(["parec", *FMT, "--latency-msec=40", "--stream-name=record", f"--monitor-stream={s[0]}",
                 "--property=node.dont-reconnect=true", "--property=node.dont-fallback=true", "--property=node.dont-move=true",
                 "--property=node.virtual=true"], stdout=subprocess.PIPE, bufsize=0, **DEV)
        except OSError: return
        threading.Thread(target=self.read, args=(self.rec,), daemon=True).start()

    def hush(self, index):
        """The pause didn't silence the player (some sites' don't): mutes the stream until the record is let go."""
        try: items = json.loads(out("pactl", "-f", "json", "list", "sink-inputs") or "[]")
        except ValueError: return
        if not any(i["index"] == index and not i["mute"] for i in items): return      # muted already, not by us
        with self.lock:
            if not self.held: return
            self.hushed = index; subprocess.run(["pactl", "set-sink-input-mute", str(index), "1"], stdout=subprocess.DEVNULL, **DEV)

    def unhush(self):
        with self.lock: index, self.hushed = self.hushed, None
        if index is None: return
        if subprocess.run(["pactl", "set-sink-input-mute", str(index), "0"], stdout=subprocess.DEVNULL, **DEV).returncode:
            # the stream is gone, but the app's next one would start muted
            subprocess.run([os.path.join(os.path.dirname(os.path.abspath(__file__)), "volume.sh"), "unmute", self.player], stdout=subprocess.DEVNULL, **DEV)

    def stop(self):
        self.unhush()
        if self.rec and self.rec.poll() is None: self.rec.terminate()
        self.rec = None

    def read(self, rec):
        left = b""
        while True:
            data = rec.stdout.read(8192)
            if not data: break
            data = left + data; cut = len(data) // FRAME * FRAME; data, left = data[:cut], data[cut:]
            with self.lock:
                if self.busy or rec is not self.rec:
                    if rec is self.rec and any(data): self.leak = time.monotonic()
                    continue
                if not any(data): self.zeros += len(data); continue      # a paused player delivers silence
                if self.zeros < 0.3 * RATE * FRAME: self.hist += bytes(self.zeros)
                self.sound = time.monotonic(); self.zeros = 0; self.hist += data
                over = len(self.hist) - KEEP * RATE * FRAME
                if over > RATE * FRAME: del self.hist[:over // FRAME * FRAME]
        rec.wait()

    def where(self, n):
        """Position of the player in seconds; n: what now() said."""
        try: pos = float(n[2])
        except ValueError: pos = 0.0
        p = out("playerctl", "-p", n[0], "position")
        try: return float(p) if float(p) > 0.5 else pos
        except ValueError: return pos

    # --- the hand
    def grab_empty(self):
        """Takes hold of the empty record, while nothing is playing."""
        if self.busy or self.now(): return False
        with self.lock: self.busy = self.held = True
        if Deck.sample is None: Deck.sample = ahh()
        self.snap = Deck.sample[:]; self.player, self.playing, self.length = None, False, 2e4
        self.known = len(self.snap) // 2; self.edge = float(self.known); self.vol = 60
        self.x = self.target = self.edge; self.r = 0.0; self.future = None
        self.throw, self.thrown = [], 0.0
        self.pos0, self.tau, self.top = 1e4, TAU, TOP                # far from both ends: the record goes round and round
        threading.Thread(target=self.play, daemon=True).start()
        return True

    def grab(self, length):
        """Takes hold of the record. length: of the track, in seconds. False if there is nothing to scratch."""
        n = self.now()
        if self.busy or not n: return False
        with self.lock:
            self.busy = self.held = True
            lack = SPARE * RATE * FRAME - len(self.hist); fill = self.spare[-lack:] if lack > 0 else b""
            heard = fill + bytes(self.hist); self.filler = len(fill) // FRAME; self.made = 0
        self.snap = array.array("h", heard)
        if len(heard) < LEAST * RATE * FRAME:
            if Deck.sample is None: Deck.sample = ahh()
            self.snap = array.array("h", [v * 3 // 5 for v in Deck.sample]) + self.snap
            self.made = len(Deck.sample) // 2; self.filler += self.made
        # (asks: what nowplaying.sh says is up to a second old)
        self.player, self.playing, self.length = n[0], (out("playerctl", "-p", n[0], "status") or n[1]) == "Playing", length
        if time.monotonic() - self.resumed < 2 and n[0] == self.told: self.playing = True      # it's still getting going
        self.since, self.leak = time.monotonic(), 0.0
        self.known = len(self.snap) // 2; self.edge = float(self.known)   # the grab point, in sample pairs
        self.x = self.target = self.edge; self.r = 0.0; self.future = None
        self.pos0, self.tau, self.vol = self.where(n), TAU, self.level
        self.top, self.throw, self.thrown = TOP, [], 0.0
        self.pausing = subprocess.Popen(["playerctl", "-p", self.player, "pause"], stdout=subprocess.DEVNULL, **DEV) if self.playing else None
        if n[3] and os.path.exists(n[3]): threading.Thread(target=self.ahead, args=(n[3], self.pos0), daemon=True).start()
        threading.Thread(target=self.play, daemon=True).start()
        return True

    def ahead(self, path, pos):
        """Local file: reads the minute after the grab point."""
        try: f = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{pos:.3f}", "-t", "60", "-i", path, "-vn", "-f", "s16le", "-ar", str(RATE),
                                 "-ac", "2", "-"], stdout=subprocess.PIPE, timeout=10, **DEV).stdout
        except (OSError, subprocess.TimeoutExpired): return
        self.future = array.array("h", f[:len(f) // FRAME * FRAME])

    def turn(self, rev):
        """The hand moved the record by rev turns (backwards: negative). Returns the new position in seconds."""
        lo = self.edge - self.pos0 * RATE
        hi = self.edge + max(0.0, self.length - 1 - self.pos0) * RATE
        self.target = min(hi, max(lo, self.target + rev * TURN * RATE))
        return self.pos0 + (self.target - self.edge) / RATE

    def spinback(self):
        """Throws the record in the hand back to the start of the track: fast, and then slower and slower. It's let go there."""
        k = int(BACK * RATE / 480); up = k // 16
        v = [THROW * (i + 1) / up if i < up else THROW * (1 - (i - up) / (k - up)) ** 1.2 for i in range(k)]
        self.thrown = sum(v); self.throw = v
    def back_at(self):
        """Position on the way of a spinback: that always takes as long, so it isn't that of what's heard."""
        return self.pos0 * sum(self.throw) / self.thrown if self.thrown else self.pos0

    def heard(self): return self.pos0 + (self.x - self.edge) / RATE      # position of the playhead
    def still(self): return abs(self.target - self.x) < RATE * 0.02
    def release(self): self.held = False

    # --- the sound
    def chunk(self, n, r1):
        """n sample pairs from the playhead on, going from speed self.r to r1."""
        buf = self.snap
        if self.future is not None: buf.extend(self.future); self.future = None; self.known = len(buf) // 2
        o = array.array("h", bytes(n * FRAME)); r, step, x, m = self.r, (r1 - self.r) / n, self.x, self.known
        if m > RATE // 5:
            per, k = 2 * m, 0
            for _ in range(n):
                r += step; x += r
                i = math.floor(x); f = x - i
                if not 0 <= i < m - 1:                    # past either end: mirrored
                    i %= per
                    if i >= m: i = per - 1 - i
                    if i >= m - 1: i = m - 2
                i += i; g = r if r >= 0 else -r; g = 1.0 if g > 0.1 else g * 10
                a = buf[i]; o[k] = int((a + (buf[i + 2] - a) * f) * g)
                a = buf[i + 1]; o[k + 1] = int((a + (buf[i + 3] - a) * f) * g); k += 2
        else: x += (self.r + r1) / 2 * n
        self.x, self.r = x, r1
        return o.tobytes()

    def play(self):
        pa, ours, theirs, n = None, None, subprocess.PIPE, 480
        try:
            if not hasattr(fcntl, "F_SETPIPE_SZ"):        # macOS: a pipe would hold too much at once, a socket needn't
                ours, theirs = socket.socketpair()
                for s in ours, theirs:
                    for size in socket.SO_SNDBUF, socket.SO_RCVBUF: s.setsockopt(socket.SOL_SOCKET, size, 4096)
            pa = subprocess.Popen(["pacat", "--playback", *FMT, "--latency-msec=25", "--stream-name=scratch",
                                   f"--volume={min(65536, self.vol * 65536 // 100)}"], stdin=theirs, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, bufsize=0)
            if ours: theirs.close(); pa.stdin = ours.makefile("wb", buffering=0); ours.close()      # (closed with the file)
            else: fcntl.fcntl(pa.stdin, fcntl.F_SETPIPE_SZ, 4096)
        except OSError: pass
        def put(data):
            try: pa.stdin.write(data); return
            except (OSError, AttributeError): time.sleep(n / RATE)
        try:
            asked = False
            while self.held:
                t = time.monotonic()
                if self.player and not asked and t - self.since > 0.5 and t - self.leak < 0.2:
                    asked = True; threading.Thread(target=self.hush, args=(self.on,), daemon=True).start()
                if self.throw:
                    put(self.chunk(n, -self.throw[0])); self.throw = self.throw[1:]
                    if not self.throw: self.target = self.edge - self.pos0 * RATE; self.held = False
                    continue
                r = (self.target - self.x) / (self.tau * RATE)
                put(self.chunk(n, max(-self.top, min(self.top, r))))
            self.letgo(put, n)
        finally:
            self.unhush()
            if pa:
                try: pa.stdin.close()
                except OSError: pass
                threading.Thread(target=pa.wait, daemon=True).start()
            with self.lock: self.busy = False; self.zeros = 0

    def letgo(self, put, n):
        if not self.player:                           # the empty record: runs out
            r0 = max(-2.0, min(2.0, self.r)); self.r = r0
            for i in range(15): put(self.chunk(n, r0 * (14 - i) / 15))
            return
        if abs(self.target - self.x) > RATE // 5: self.x = self.target       # too fast to follow: it's where the hand is
        self.x = max(self.x, self.edge - self.pos0 * RATE)
        r0 = self.r = max(-1.0, min(2.0, self.r)); run = SPINUP * RATE * (r0 + 1) / 2
        spin = self.playing and not self.thrown and (not self.made or self.x >= self.made) and self.x + run < self.known     # enough real audio to spin back up with
        end = self.x + (run if spin else 0)
        pos = max(0.0, self.pos0 + (end - self.edge) / RATE)
        with self.lock:                                       # keep what was heard up to here
            size = (int(end) - self.filler) * FRAME
            if 0 < size <= len(self.hist): self.forget(size)
            elif abs(end - self.edge) > RATE // 20: self.forget()
        self.pos, self.at = pos, time.monotonic(); self.quiet = self.at + 4
        moved = abs(end - self.edge) > RATE // 20
        def back():
            if moved:
                out("playerctl", "-p", self.player, "position", f"{pos:.3f}")
                try: open(os.path.join(CACHE, "seek-" + self.player), "w").write(f"{int(pos)}\n")
                except OSError: pass
        t = threading.Thread(target=back); t.start(); started = False
        if spin:
            c = int(SPINUP * RATE / n)
            for i in range(c):
                put(self.chunk(n, r0 + (1 - r0) * (i + 1) / c))
                if not started and i > c * 0.6 and not t.is_alive(): started = True; self.resume()
        t.join()
        if self.playing and not started: self.resume()

    def resume(self):
        self.unhush()
        if self.pausing:                              # the pause goes first
            try: self.pausing.wait(2)
            except subprocess.TimeoutExpired: pass
        self.resumed, self.told = time.monotonic(), self.player
        subprocess.Popen(["playerctl", "-p", self.player, "play"], stdout=subprocess.DEVNULL, **DEV)
        threading.Thread(target=self.insist, args=(self.player, self.resumed), daemon=True).start()

    def insist(self, player, when):
        """Some browsers miss it while they seek: tells them once more."""
        time.sleep(1)
        if self.busy or self.resumed != when or out("playerctl", "-p", player, "status") != "Paused": return
        subprocess.Popen(["playerctl", "-p", player, "play"], stdout=subprocess.DEVNULL, **DEV)
