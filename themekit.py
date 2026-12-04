"""The settings screen's color picker, and saving, sharing and importing themes (used by settings.py)."""
import colorsys, os, re, shutil, subprocess

HEX = r"#[0-9A-Fa-f]{6}"
# the settings a theme made here carries: its colors and font, so a shared one changes nothing else of yours
COUNT = {"background": 1, "foreground": 1, "main_color": 1, "accent_color": 1, "dim_color": 1, "off_color": 1,
         "bar_colors": 6, "label_colors": 2, "hint_color": 1, "album_color": 1, "playlist_color": 1}
FONT = {"font": r"[A-Za-z0-9][A-Za-z0-9 ._+-]{0,79}", "font_size": r"([6-9]|[1-3][0-9]|4[0-8])(\.[0-9]+)?"}
KEYS = (*FONT, *COUNT)
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
GW = 32                                           # columns of the picker's grid and hue bar

NAME_MAX, ABOUT_MAX = 24, 80      # characters in a theme's name and description: they fit beside each other in the lists

def slug(text):
    """A theme's file name for what was typed ("" if nothing of it can be used)."""
    return re.sub(r"[^a-z0-9_]+", "-", text.strip().lower()).strip("-_")[:NAME_MAX].strip("-_")

def tidy(text, most=200):
    """A description as one line that's safe to show (it may be someone else's text)."""
    return " ".join("".join(c for c in text if c.isprintable()).split())[:most]

def about_of(text):
    """A theme file's description: its first line, a comment ("" if it has none, or only the made-up one)."""
    first = text.split("\n", 1)[0].strip()
    if not first.startswith("#"): return ""
    got = tidy(first.lstrip("#"))
    return "" if got.startswith("name:") or got.endswith(": a Needle Drop theme") else got[:ABOUT_MAX].rstrip()

def text_of(name, colors, about=""):
    return "".join([f"# {tidy(about, ABOUT_MAX) or name + ': a Needle Drop theme'}\n", f"# name: {name}\n"] + [f"{k} = {colors[k]}\n" for k in KEYS if k in colors])

def parse(text):
    """(name, colors) of a shared theme. Only colors and a font that are well formed are taken: it's someone else's text."""
    name, colors = "", {}
    for line in text[:20000].splitlines():
        line = line.strip()
        m = re.fullmatch(r"#\s*name:\s*(.+)", line)
        if m: name = slug(m.group(1)); continue
        m = re.fullmatch(r"([a-z_]+)\s*=\s*(.+)", line)
        if m and m.group(1) in FONT:
            if re.fullmatch(FONT[m.group(1)], m.group(2)): colors[m.group(1)] = m.group(2)
        elif m and m.group(1) in COUNT:
            got = m.group(2).split()
            if len(got) == COUNT[m.group(1)] and all(re.fullmatch(HEX, c) for c in got): colors[m.group(1)] = " ".join(got)
    return name or "imported", colors

def clipboard(text=None):
    """Copies text, or without it reads the clipboard. None if that didn't work."""
    read = text is None
    ways = [["pbpaste"] if read else ["pbcopy"], ["wl-paste", "-n"] if read else ["wl-copy"],
            ["xclip", "-selection", "clipboard"] + (["-o"] if read else []),
            ["qdbus6", "org.kde.klipper", "/klipper", "getClipboardContents" if read else "setClipboardContents"],
            ["kitten", "clipboard"] + (["--get-clipboard"] if read else [])]
    for cmd in ways:
        if not shutil.which(cmd[0]): continue
        if cmd[0] == "qdbus6" and not read: cmd = cmd + [text]
        try:
            # (not captured when copying: wl-copy and xclip stay behind, holding the pipe)
            r = subprocess.run(cmd, input=None if read else text, text=True, timeout=20,
                               stdout=subprocess.PIPE if read else subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired, UnicodeDecodeError): continue
        if r.returncode == 0: return r.stdout if read else ""
    return None

def to_hex(h, s, v): return "#" + "".join(f"{round(c * 255):02x}" for c in colorsys.hsv_to_rgb(h, s, v))

def cell(c): return ";".join(str(int(c[i:i + 2], 16)) for i in (1, 3, 5))

def keys_bar(color, text, width):
    """The keys of what's open, on a backdrop of their own (like the tab that's shown)."""
    return f"{color}\x1b[1;7m{text[:width].center(width)}\x1b[0m"

BUTTONS = ("use", "cancel", "theme")             # "theme": the default, the theme's color

class Picker:
    """Picks the colors of a setting (one, or several with a slot each): a hue bar, a grid of its shades, a hex box."""
    def __init__(self, key, title, colors):
        self.key, self.title, self.colors, self.slot = key, title, list(colors), 0
        self.first, self.was = list(colors), ""    # the colors, and the setting's value, when it was opened
        self.box = (0, 0, 0, 0)                   # where it's drawn: left, top, right, bottom
        self.rows, self.hits = 8, []
        self.on = None                            # the button the keys are on, one of BUTTONS (None: the colors)
        self.cursor = None                        # where in the hex code, while it's being changed by hand
        self.held = None                          # "grid" or "hue": where the button was pressed, while it's held
        self.load()

    def load(self):
        c = self.colors[self.slot]; self.typed = c; self.cursor = None
        self.follow()

    def follow(self):
        """The grid and the hue bar on the color there is now."""
        c = self.colors[self.slot]
        self.h, self.s, self.v = colorsys.rgb_to_hsv(*(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)))

    def mix(self):
        self.colors[self.slot] = self.typed = to_hex(self.h, self.s, self.v); self.cursor = None

    def pick_slot(self, n):
        self.slot = n % len(self.colors); self.load()

    def leave_hex(self):
        """Out of the hex box: it shows the color there is (a code not finished is dropped)."""
        self.cursor = None; self.typed = self.colors[self.slot]

    def edit_hex(self, k):
        """A key while the hex code is being changed by hand. The color follows as soon as the code is whole."""
        t, at = self.typed, self.cursor
        if k == "esc": return self.leave_hex()
        if k == "enter":
            if re.fullmatch(HEX, t): self.cursor = None; self.on = "use"
            return None
        if k == "left": at -= 1
        elif k == "right": at += 1
        elif k == "home": at = 1
        elif k == "end": at = len(t)
        elif k == "backspace":
            if at > 1: t = t[:at - 1] + t[at:]; at -= 1
        elif k == "delete": t = t[:at] + t[at + 1:]
        elif k == "ctrl-u": t, at = "#", 1
        elif len(k) == 1 and k in "0123456789abcdefABCDEF":
            if len(t) < 7: t = t[:at] + k.lower() + t[at:]; at += 1
            elif at < 7: t = t[:at] + k.lower() + t[at + 1:]; at += 1      # (a whole one: typed over)
        self.typed, self.cursor = t, max(1, min(len(t), at))
        if re.fullmatch(HEX, t): self.colors[self.slot] = t; self.follow()
        return None

    def key_press(self, k):
        """"use", "cancel", "theme" (the default: the theme's color again) or None."""
        if self.cursor is not None:
            if k in ("up", "down", "tab", "shift-tab", "pgup", "pgdn", "[", "]"):      # (on to the colors again)
                self.leave_hex()
                if k in ("up", "down"): return None
            else: return self.edit_hex(k)
        if k in ("esc", "delete"): return "cancel"
        if k == "backspace": return None              # (only for rubbing out in the hex box)
        if self.on:
            n = BUTTONS.index(self.on)
            if k in ("enter", " "): return self.on
            if k in ("left", "right", "tab", "shift-tab"):
                self.on = BUTTONS[(n + (-1 if k in ("left", "shift-tab") else 1)) % len(BUTTONS)]; return None
            if k == "down": return None
            self.on = None                            # up, or anything else: back to the colors, picking again
            if k == "up": return None
        if k == "enter": self.on = "use"; return None
        if k in ("left", "right"): self.s = min(1, max(0, self.s + (1 if k == "right" else -1) / (GW - 1))); self.mix()
        elif k in ("up", "down"): self.v = min(1, max(0, self.v + (1 if k == "up" else -1) / max(1, self.rows - 1))); self.mix()
        elif k in ("pgup", "pgdn", "[", "]"): self.h = (self.h + (1 if k in ("pgdn", "]") else -1) / GW) % 1; self.mix()
        elif k in ("tab", "shift-tab"): self.pick_slot(self.slot + (1 if k == "tab" else -1))
        elif len(k) == 1 and k in "#0123456789abcdefABCDEF":      # typed straight away: a new code
            self.typed, self.cursor = "#", 1
            if k != "#": self.edit_hex(k)
        return None

    def inside(self, x, y):
        left, top, right, bottom = self.box
        return left <= x < right and top <= y < bottom

    def click(self, x, y):
        """"use", "cancel", "theme" or None; x, y from 0."""
        for row, a, b, what in self.hits:
            if row != y or not a <= x < b: continue
            self.on = None
            if what[0] == "hex":                      # into the box, where clicked
                if self.cursor is None: self.typed = self.colors[self.slot]
                self.cursor = max(1, min(len(self.typed), x - a - 5)); return None
            if self.cursor is not None: self.leave_hex()
            if what[0] in ("grid", "hue"): self.held = what[0]; self.drag(x, y)
            elif what[0] == "slot": self.pick_slot((x - a) // 3)
            else: return what[0]
        return None

    def drag(self, x, y):
        """The mouse, moved to x, y with the button held: the color follows, also past the edge of where it started."""
        if not self.held: return
        top, left = next((row, a) for row, a, _, what in self.hits if what[0] == self.held)
        c = min(GW - 1, max(0, x - left))
        if self.held == "hue": self.h = c / GW
        else: self.s, self.v = c / (GW - 1), 1 - min(self.rows - 1, max(0, y - top)) / max(1, self.rows - 1)
        self.mix()

    def draw(self, cols, rows, A, M, D, under):
        """The box, in the middle of the screen; A, M, D: the escapes of the accent, main and dim colors."""
        R, W = "\x1b[0m", GW + 2
        many = len(self.colors) > 1
        self.rows = max(3, min(8, rows - 10 - many)); high = self.rows + 7 + many      # (with two rows of keys)
        x, y = max(0, cols - W - 4), max(0, (rows - high) // 2)      # to the right: the color boxes stay in sight
        self.box = (x, y, x + W + 2, y + high)
        out, self.hits = [], []
        def line(body, width):
            nonlocal y
            out.append(f"\x1b[{y + 1};{x + 1}H{A}│{R} {body}{R}{' ' * (W - 1 - width)}{A}│{R}\x1b[K"); y += 1
        title = f" {self.title} "[:W]
        out.append(f"\x1b[{y + 1};{x + 1}H{A}┌{M}{title}{R}{A}{'─' * (W - len(title))}┐{R}\x1b[K"); y += 1
        if many:
            body = "".join(f"\x1b[38;2;{cell(c)}m{'[' if n == self.slot else ' '}█{']' if n == self.slot else ' '}" for n, c in enumerate(self.colors))
            self.hits.append((y, x + 2, x + 2 + 3 * len(self.colors), ("slot",))); line(body, 3 * len(self.colors))
        at = (round(self.s * (GW - 1)), round((1 - self.v) * (self.rows - 1)))
        for r in range(self.rows):
            body = ""
            for c in range(GW):
                col = to_hex(self.h, c / (GW - 1), 1 - r / max(1, self.rows - 1))
                mark = ("\x1b[38;2;0;0;0m" if self.v > 0.6 and self.s < 0.7 else "\x1b[38;2;255;255;255m") + "+" if (c, r) == at else " "
                body += f"\x1b[48;2;{cell(col)}m{mark}"
            self.hits.append((y, x + 2, x + 2 + GW, ("grid", r))); line(body, GW)
        hue = int(self.h * GW) % GW
        body = "".join(f"\x1b[48;2;{cell(to_hex(c / GW, 1, 1))}m\x1b[38;2;0;0;0m{'▲' if c == hue else ' '}" for c in range(GW))
        self.hits.append((y, x + 2, x + 2 + GW, ("hue",))); line(body, GW)
        code, width = self.typed, len(self.typed)
        if self.cursor is not None:
            t = code + " "; code = f"{t[:self.cursor]}\x1b[7m{t[self.cursor]}\x1b[27m{t[self.cursor + 1:]}"; width = len(t)
        self.hits.append((y, x + 2, x + 15, ("hex",)))
        line(f"Hex: {under(('hex',), code)}{' ' * (13 - width)}\x1b[48;2;{cell(self.colors[self.slot])}m{' ' * 10}", 28)
        button = lambda act, text: (f"{M}\x1b[7m" if self.on == act else A) + under((act,), f"[ {text} ]") + R
        at, parts = x + 2, []
        for act, text in (("use", "Use"), ("cancel", "Cancel"), ("theme", "Default")):
            self.hits.append((y, at, at + len(text) + 4, (act,))); at += len(text) + 5
            parts.append(button(act, text))
        line(" ".join(parts), at - x - 3)
        keys = " \u2190\u2192: choose  \u2191: back  Enter: confirm " if self.on else (" Tab: next " if many else " ") + "[ ]: hue  Enter: done "
        out.append(f"\x1b[{y + 1};{x + 1}H{A}└{'─' * W}┘{R}\x1b[K")
        out.append(f"\x1b[{y + 2};{x + 1}H{keys_bar(M, keys, W + 2)}\x1b[K")
        if self.cursor is not None: keys = " \u2190\u2192: move  Enter: done  Esc: back "
        out[-1] = f"\x1b[{y + 2};{x + 1}H{keys_bar(M, keys, W + 2)}\x1b[K"
        more = "Type or erase the hex code" if self.cursor is not None else "Esc/Del/right click outside: cancel"
        out.append(f"\x1b[{y + 3};{x + 1}H{keys_bar(M, more, W + 2)}\x1b[K")
        return "".join(out)
