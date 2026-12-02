"""Turns the record of the now-playing panel into a turntable (used by panel-mouse.py).
Players can't play at other speeds, so the last KEEP seconds of the player's own audio stream are kept
in memory (never on disk). Grabbing the record pauses the player and plays that audio at the speed of
the hand, backwards too; letting go seeks the player to where the record was left.
Streams: what comes after the grab is unknown, so past that point the latest audio is mirrored.
Local files: the part after the grab is read from the file."""
import array, fcntl, json, math, os, re, subprocess, threading, time
RATE, KEEP = 48000, 90
TURN = 1.8                    # seconds of music per turn: 33 1/3 rpm
FRAME = 4                     # bytes per stereo sample pair (s16)
TAU, TOP = 0.03, 12.0         # how closely the sound follows the hand (s), fastest speed
GLIDE = 0.12                  # the same for the mouse wheel: each notch is a push that runs out
SPINUP = 0.35                 # seconds the record takes to get back up to speed
DEV = dict(stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
FMT = ["--raw", "--format=s16le", f"--rate={RATE}", "--channels=2", "--client-name=music-viz"]
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "music-viz")

def out(*cmd):
    try: return subprocess.run(cmd, stdout=subprocess.PIPE, timeout=2, text=True, **DEV).stdout.strip()
    except (OSError, subprocess.TimeoutExpired): return ""

def stream(player):
    """(index, percent) of the stream the player is playing on, or None."""
    n = player.split(".")[0].lower(); hits = []
    try: items = json.loads(out("pactl", "-f", "json", "list", "sink-inputs") or "[]")
    except ValueError: return None
    for i in items:
        pr = i.get("properties", {})
        if not any(n in str(pr.get(k, "")).lower() for k in ("application.name", "application.process.binary", "application.id", "node.name")): continue
        v = [c["value"] for c in i["volume"].values()]
        hits.append((bool(i.get("corked")), i["index"], round(max(v) * 100 / 65536) if v else 100))
    return min(hits)[1:] if hits and not min(hits)[0] else None

class Deck:
    def __init__(self, run):
        self.run, self.lock = run, threading.RLock()
        self.hist, self.zeros = bytearray(), 0        # audio heard so far, newest last; silence not yet added
        self.key, self.pos, self.at, self.rec, self.level = None, 0.0, 0.0, None, 100
        self.held = self.busy = False                 # record in hand; player not back yet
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
        while True:
            time.sleep(0.5)
            if self.busy: continue
            n = self.now(); on = bool(n) and n[1] == "Playing"
            idle = 0 if on else idle + 1
            if not on:
                if idle > 20: self.stop()
                continue
            try: pos = float(n[2])
            except ValueError: pos = None
            t = time.monotonic(); key = (n[0], n[4])
            if key != self.key:
                with self.lock: self.hist.clear(); self.zeros = 0
                if self.key and self.key[0] != key[0]: self.stop()
                self.key, self.pos, self.at = key, pos or 0.0, t
            elif pos is not None and t > self.quiet:
                if abs(pos - self.pos) > 3 and (pos < self.pos - 3 or pos - self.pos > t - self.at + 3):    # seeked elsewhere
                    with self.lock: self.hist.clear(); self.zeros = 0
                if pos != self.pos: self.pos, self.at = pos, t
            if not self.rec or self.rec.poll() is not None: self.start(n[0])

    def start(self, player):
        s = stream(player)
        if not s: return
        self.level = s[1]
        # the node.* properties: follow this stream only, never another source (like a microphone)
        try: self.rec = subprocess.Popen(["parec", *FMT, "--latency-msec=40", "--stream-name=record", f"--monitor-stream={s[0]}",
                 "--property=node.dont-reconnect=true", "--property=node.dont-fallback=true", "--property=node.dont-move=true",
                 "--property=node.virtual=true"], stdout=subprocess.PIPE, bufsize=0, **DEV)
        except OSError: return
        threading.Thread(target=self.read, args=(self.rec,), daemon=True).start()

    def stop(self):
        if self.rec and self.rec.poll() is None: self.rec.terminate()
        self.rec = None

    def read(self, rec):
        left = b""
        while True:
            data = rec.stdout.read(8192)
            if not data: break
            data = left + data; cut = len(data) // FRAME * FRAME; data, left = data[:cut], data[cut:]
            with self.lock:
                if self.busy: continue
                if not any(data): self.zeros += len(data); continue      # a paused player delivers silence
                if self.zeros < 0.3 * RATE * FRAME: self.hist += bytes(self.zeros)
                self.zeros = 0; self.hist += data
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
    def grab(self, length):
        """Takes hold of the record. length: of the track, in seconds. False if there is nothing to scratch."""
        n = self.now()
        if self.busy or not n: return False
        with self.lock:
            self.busy = self.held = True
            self.snap = array.array("h", bytes(self.hist))
        self.player, self.playing, self.length = n[0], n[1] == "Playing", length
        self.known = len(self.snap) // 2; self.edge = float(self.known)   # the grab point, in sample pairs
        self.x = self.target = self.edge; self.r = 0.0; self.future = None
        self.pos0, self.tau = self.where(n), TAU
        if self.playing: subprocess.Popen(["playerctl", "-p", self.player, "pause"], stdout=subprocess.DEVNULL, **DEV)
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
        pa, n = None, 480
        try:
            pa = subprocess.Popen(["pacat", "--playback", *FMT, "--latency-msec=25", "--stream-name=scratch",
                                   f"--volume={min(65536, self.level * 65536 // 100)}"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, bufsize=0)
            fcntl.fcntl(pa.stdin, fcntl.F_SETPIPE_SZ, 4096)
        except OSError: pass
        def put(data):
            try: pa.stdin.write(data); return
            except (OSError, AttributeError): time.sleep(n / RATE)
        try:
            while self.held:
                r = (self.target - self.x) / (self.tau * RATE)
                put(self.chunk(n, max(-TOP, min(TOP, r))))
            self.letgo(put, n)
        finally:
            if pa:
                try: pa.stdin.close()
                except OSError: pass
                threading.Thread(target=pa.wait, daemon=True).start()
            with self.lock: self.busy = False; self.zeros = 0

    def letgo(self, put, n):
        self.x = max(self.x, self.edge - self.pos0 * RATE)
        r0 = self.r = max(-1.0, min(2.0, self.r)); run = SPINUP * RATE * (r0 + 1) / 2
        spin = self.playing and self.x + run < self.known     # enough real audio to spin back up with
        end = self.x + (run if spin else 0)
        pos = max(0.0, self.pos0 + (end - self.edge) / RATE)
        with self.lock:                                       # keep what was heard up to here
            size = int(end) * FRAME
            if 0 < size <= len(self.hist): del self.hist[size:]
            elif abs(end - self.edge) > RATE // 20: self.hist.clear()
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

    def resume(self): subprocess.Popen(["playerctl", "-p", self.player, "play"], stdout=subprocess.DEVNULL, **DEV)
