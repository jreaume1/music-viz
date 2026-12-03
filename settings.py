#!/usr/bin/env python3
"""The settings screen: a form for ~/.config/music-viz/config, in the panel's window (settings.sh opens it in a tab).
Mouse or keyboard: up and down (or Tab) move between settings, Enter or a click changes one, Esc goes back.
  settings.py              the form. Exit code: 0 nothing saved, 10 saved and restart, 11 saved, 12 edit the file by hand
  settings.py --example    prints a config with every setting at its default, explained (config.example)
  settings.py --ensure     writes that to your config if you have none yet"""
import os, re, signal, subprocess, sys, termios, textwrap, tty

HERE = os.path.dirname(os.path.realpath(__file__))
CONFDIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "music-viz")
CONF = os.path.join(CONFDIR, "config")
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "music-viz")
SHARE = next((d for d in (HERE, "/usr/share/music-viz") if os.path.isdir(os.path.join(d, "themes"))), HERE)
THEMEDIRS = [os.path.join(CONFDIR, "themes"), os.path.join(SHARE, "themes")]      # yours first, as in music-viz
MAC = sys.platform == "darwin"
HEX = r"#[0-9A-Fa-f]{6}"
LINE = "\u2500"

# what music-viz starts with when neither the config nor the theme says otherwise (as in music-viz)
DEFAULTS = {"width": "1008", "height": "490", "theme": "default", "font": "FiraCode Nerd Font", "font_size": "12",
            "opacity": "0.6", "browser": "default", "hints": "on", "background": "#202020", "foreground": "#dddddd",
            "main_color": "#ff5ef1", "accent_color": "#5ef1ff", "dim_color": "#78788c", "off_color": "#626271",
            "bar_colors": "#5ef1ff #5ea1ff #8a6bff #bd5eff #ff5ef1 #ff5e8a", "label_colors": "#bd5eff #5ef1ff",
            "hint_color": "#bd5eff", "album_color": "#5ea1ff", "playlist_color": "#8a6bff", "sources": "spotify soundcloud youtube elisa browser", "brand_colors": "on"}
if MAC: DEFAULTS["sources"] = "spotify soundcloud youtube music browser"      # (as sources.py)
LOOK = ("background", "foreground", "main_color", "accent_color", "dim_color", "off_color", "bar_colors", "label_colors",
        "hint_color", "album_color", "playlist_color")

# group, key, label, kind, explanation (shown under the form, and written above the setting in the config)
FIELDS = [
    ("Window", "width", "Width", "int",
     "How wide the panel's window is, in pixels. The record, the track details and the visualizer all scale to fit."),
    ("Window", "height", "Height", "int",
     "How tall the panel's window is, in pixels. The visualizer gets whatever height the record and the track details "
     "don't need."),
    ("Look", "theme", "Theme", "theme",
     "The colors of the whole panel: its text, buttons, visualizer bars and the record's label. The paintbrush under "
     "the visualizer tries themes out on the spot; the one chosen here is the one it starts with. Your own themes go "
     "in ~/.config/music-viz/themes, as <name>.theme files."),
    ("Look", "font", "Font", "font",
     "The font for all of the panel's text. It has to be a Nerd Font: those have the icons the panel uses for its "
     "buttons, which show as empty boxes in other fonts."),
    ("Look", "font_size", "Font size", "num",
     "The size of the panel's text, in points. Bigger text needs a bigger window to fit everything."),
    ("Look", "opacity", "Background opacity", "opacity",
     "How see-through the panel's background is, from 0 (fully see-through: only the text and pictures show) "
     "to 1 (solid)."),
    ("Browser", "browser", "Browser", "browser",
     "The browser the panel opens: the Browser, SoundCloud and YouTube buttons under \"Nothing playing\" start it or "
     "bring it forward. \"Default browser\" is whichever one your system uses for links. Links for a song that's "
     "playing always open in the browser that plays it."),
    ("Browser", "hints", "Setup hints", "toggle",
     "A line under the track that suggests the music-viz browser script while YouTube or SoundCloud plays without it, "
     "or the Spicetify extension while Spotify plays without it. Clicking it opens a page that explains what they "
     "add. It goes away by itself once they're set up."),
    ("Sources", "sources", "Source buttons", "text",
     "The buttons under \"Nothing playing\", in order, separated by spaces (on a Mac, music is the Music app). Apps that aren't installed are left out. Web players you can add: "
     "spotify-web, apple-music, tidal, amazon-music, pandora, iheartradio. Your own go in "
     "~/.config/music-viz/sources, as <name>.source files: copy one of /usr/share/music-viz/sources to start from."),
    ("Sources", "brand_colors", "Brand colors", "toggle",
     "Each source's button and the source under the track in its own color: green for Spotify, orange for "
     "SoundCloud, red for YouTube. Off: in the theme's accent color, like the other buttons."),
    ("Colors", "background", "Background", "color", "The panel's background color."),
    ("Colors", "foreground", "Plain text", "color", "The color of plain text, such as the time under the record."),
    ("Colors", "main_color", "Titles and bars", "color",
     "The song's title, the progress and volume bars, and links under the mouse."),
    ("Colors", "accent_color", "Artist and buttons", "color", "The artist's name and the buttons you can use."),
    ("Colors", "album_color", "Album", "color", "The album line under the track: its icon and its name."),
    ("Colors", "playlist_color", "Playlist", "color", "The playlist line, when a song plays from one: its icon and its name."),
    ("Colors", "dim_color", "Dim text", "color", "The times beside the progress bar and other less important text."),
    ("Colors", "off_color", "Unavailable buttons", "color",
     "Buttons that don't work right now, such as next when the player doesn't allow it."),
    ("Colors", "bar_colors", "Visualizer", "colors6",
     "The visualizer's colors, from the bottom to the top: six of them, separated by spaces."),
    ("Colors", "label_colors", "Record label", "colors2",
     "The record's label when the song has no cover art: a gradient of two colors, from the top to the bottom."),
    ("Colors", "hint_color", "Setup hints", "color",
     "The line under the track that suggests the browser script or the Spotify extension."),
]
GROUPS = {"Window": "", "Look": "", "Browser": "", "Sources": "",
          "Colors": "Each one comes from the theme unless you set it here. Clear one to go back to the theme's."}

def valid(k, v):
    """As the launcher's valid(): whether music-viz takes v for k."""
    kind = next(f[3] for f in FIELDS if f[1] == k)
    return bool({
        "int": lambda: re.fullmatch(r"[1-9][0-9]{1,4}", v),
        "num": lambda: re.fullmatch(r"[0-9]+(\.[0-9]+)?", v) and float(v) > 0,
        "opacity": lambda: re.fullmatch(r"0(\.[0-9]+)?|1(\.0+)?", v),
        "font": lambda: v.strip(),
        "theme": lambda: re.fullmatch(r"[A-Za-z0-9_-]+", v),
        "browser": lambda: re.fullmatch(r"default|auto|firefox|librewolf|zen|chrome|chromium|brave|edge|vivaldi|opera|safari|arc", v),
        "toggle": lambda: v in ("on", "off"),
        "text": lambda: v == "" or re.fullmatch(r"[a-z0-9][a-z0-9_-]*(\s+[a-z0-9][a-z0-9_-]*)*", v),
        "color": lambda: re.fullmatch(HEX, v),
        "colors6": lambda: re.fullmatch(rf"{HEX}( +{HEX}){{5}}", v),
        "colors2": lambda: re.fullmatch(rf"{HEX} +{HEX}", v),
    }[kind]())

def read_settings(path):
    """{key: value} of a config or theme file, and its lines music-viz doesn't know (kept as they are)."""
    got, other = {}, []
    try: lines = open(path, encoding="utf-8").read().splitlines()
    except OSError: return got, other
    for line in lines:
        if re.match(r"\s*(#|$)", line): continue
        m = re.match(r"\s*([a-z_]+)\s*=\s*(.*\S)\s*$", line)
        if m and m.group(1) in DEFAULTS: got[m.group(1)] = m.group(2)
        else: other.append(line)
    return got, other

def themes():
    """{name: (description, its settings)}, sorted by name."""
    out = {}
    for d in reversed(THEMEDIRS):                     # (yours replace built-in ones of the same name)
        try: names = os.listdir(d)
        except OSError: continue
        for f in names:
            if not f.endswith(".theme"): continue
            p = os.path.join(d, f)
            try: first = open(p, encoding="utf-8").readline()
            except OSError: continue
            out[f[:-6]] = (first.lstrip("#").strip() if first.startswith("#") else "", read_settings(p)[0])
    return dict(sorted(out.items()))

def browsers():
    """[(key, name)] this computer has, the system's default first."""
    try: out = subprocess.run([sys.executable, "-I", os.path.join(HERE, "browser.py"), "list"], capture_output=True,
                              text=True, timeout=15).stdout
    except (OSError, subprocess.TimeoutExpired): out = ""
    return [tuple(l.split("\t", 1)) for l in out.splitlines() if "\t" in l]

def fonts():
    """The Nerd Fonts installed, by family (fontconfig: Linux, and macOS with Homebrew's fontconfig)."""
    try: out = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired): return []
    names = {n.strip() for l in out.splitlines() for n in l.split(",")}
    return sorted(n for n in names if re.search(r"Nerd Font( Mono)?$", n))

def config_text(values, theme_look, other=()):
    """The config file for these values. Settings at their default are written commented out, with that default;
    colors not set are written commented out with the theme's."""
    w = lambda text, lead="# ": textwrap.fill(text, 100, initial_indent=lead, subsequent_indent=lead)
    out = [w("music-viz settings."),
           "#",
           w("The settings screen writes this file: click the gear at the panel's top right. You can also edit it in "
             "any text editor. Each setting is a line of its own, \"name = value\". A line that starts with # is a "
             "note, and music-viz skips it: so \"#width = 1008\" leaves width at its default, which is the value "
             "shown. Restart music-viz after changing this file by hand.")]
    group = None
    for g, k, label, kind, text in FIELDS:
        if g != group:
            group = g; out += ["", "", f"# ---- {g} " + "-" * (95 - len(g))]
            if GROUPS[g]: out += ["#", w(GROUPS[g])]
        v = values.get(k, "")
        out += ["", w(f"{label}: {text}")]
        if k == "theme": out.append(f"theme = {v or DEFAULTS['theme']}")      # (always: the paintbrush's choice would win)
        elif k in LOOK: out.append(f"{k} = {v}" if v else f"#{k} = {theme_look.get(k, DEFAULTS[k])}")
        elif v and v != DEFAULTS[k]: out.append(f"{k} = {v}")
        else: out.append(f"#{k} = {DEFAULTS[k]}")
    if other: out += ["", "", "# ---- Lines music-viz doesn't know (kept as they were) " + "-" * 45] + list(other)
    return "\n".join(out) + "\n"

def write_config(text):
    os.makedirs(CONFDIR, exist_ok=True)
    tmp = CONF + ".new"
    with open(tmp, "w", encoding="utf-8") as f: f.write(text)
    os.replace(tmp, CONF)

# ---------------------------------------------------------------- the form

def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))

def panel_colors():
    """The panel's colors now, as "r;g;b" (the theme it shows), for this screen to match."""
    c = {"MAIN": "255;94;241", "ACCENT": "94;241;255", "DIM": "120;120;140", "OFF": "98;98;113"}
    try:
        for line in open(os.path.join(CACHE, "colors"), encoding="utf-8"):
            k, _, v = line.strip().partition("=")
            if k.startswith("MUSICVIZ_") and k[9:] in c and re.fullmatch(r"\d+;\d+;\d+", v): c[k[9:]] = v
    except OSError: pass
    return c

def current_theme(saved):
    """The theme the panel shows now: what the paintbrush last picked, else the config's."""
    try:
        for line in open(os.path.join(CACHE, "colors"), encoding="utf-8"):
            if line.startswith("MUSICVIZ_THEME="): return line.strip().split("=", 1)[1] or saved
    except OSError: pass
    return saved

class Form:
    def __init__(self):
        self.themes, self.browsers, self.fonts = themes(), browsers(), fonts()
        got, self.other = read_settings(CONF)
        if got.get("browser") == "auto": got["browser"] = "default"
        self.values = {k: got.get(k, "" if k in LOOK else DEFAULTS[k]) for k in DEFAULTS}
        t = current_theme(self.values["theme"])
        if t in self.themes: self.values["theme"] = t
        self.saved = dict(self.values)
        self.c = panel_colors()
        self.items = []                               # ("head", group) or ("field", index into FIELDS)
        group = None
        for i, f in enumerate(FIELDS):
            if f[0] != group: group = f[0]; self.items.append(("head", group))
            self.items.append(("field", i))
        self.buttons = [("Save and restart", "restart"), ("Save", "save"), ("Edit the file", "file"), ("Cancel", "cancel")]
        self.focus = 1                                # an item, or len(items) + n for button n
        self.top = 0                                  # first row of the form shown
        self.edit = None                              # [text, cursor] while typing in a box
        self.menu = None                              # [options [(value, text, swatches)], highlighted, scroll] while open
        self.message = ""                             # a problem to show instead of the explanation
        self.asking = None                            # what to do on y, while asking whether to throw changes away
        self.hits = []

    # --- values
    def look(self):
        """The colors the chosen theme gives (the defaults where it says nothing)."""
        t = self.themes.get(self.values["theme"], ("", {}))[1]
        return {k: t.get(k, DEFAULTS[k]) for k in LOOK}

    def shown(self, k):
        return self.values[k] or self.look().get(k, DEFAULTS[k])

    def field(self):
        if self.focus < len(self.items) and self.items[self.focus][0] == "field": return FIELDS[self.items[self.focus][1]]
        return None

    def options(self, f):
        k = f[1]
        if k == "theme":
            return [(n, n, [d[1].get(x, DEFAULTS[x]) for x in ("background", "main_color", "accent_color", "dim_color")],
                     d[0]) for n, d in self.themes.items()]
        if k == "browser":
            bs = self.browsers or [("firefox", "Firefox")]
            opts = [("default", f"Default browser ({bs[0][1]})", [], "")] + [(b, n, [], "") for b, n in bs]
            if self.values[k] not in [o[0] for o in opts]: opts.append((self.values[k], self.values[k].title() + " (not found)", [], ""))
            return opts
        if k == "font":
            opts = [(n, n, [], "") for n in self.fonts]
            if self.values[k] not in self.fonts: opts.insert(0, (self.values[k], self.values[k], [], "not found" if self.fonts else ""))
            return opts + [("\0type", "Type a name...", [], "")]
        return []

    # --- drawing
    def sgr(self, name, bold=False):
        return f"\x1b[{'1;' if bold else '22;'}38;2;{self.c[name]}m"

    def swatch(self, h):
        return f"\x1b[38;2;{';'.join(map(str, rgb(h)))}m██\x1b[39m" if re.fullmatch(HEX, h) else "  "

    def value_text(self, f, focused):
        """(text with colors, its width) of a setting's value."""
        k, kind, v = f[1], f[3], self.values[f[1]]
        D, A, M, R = self.sgr("DIM"), self.sgr("ACCENT"), self.sgr("MAIN", True), "\x1b[22;39m"
        if self.edit is not None and focused:
            t, cur = self.edit
            box = t + " "
            return f"{M}[ {R}{box[:cur]}\x1b[7m{box[cur]}\x1b[27m{box[cur + 1:]}{M} ]{R}", len(box) + 4
        if kind == "toggle":
            on = v == "on"
            a = (f"{A}● On{R}", f"{D}○ Off{R}") if on else (f"{D}○ On{R}", f"{A}● Off{R}")
            return f"{a[0]}    {a[1]}", 12
        if kind in ("color", "colors6", "colors2"):
            cols = self.shown(k).split()
            sw = " ".join(self.swatch(x) for x in cols)
            note = f"  {D}{' '.join(cols)}  (from the theme){R}" if not v else f"  {' '.join(cols)}"
            return sw + note, len(cols) * 3 - 1 + len(note) - (len(D) + len(R) if not v else 0)
        if kind in ("theme", "browser", "font"):
            o = next((o for o in self.options(f) if o[0] == v), (v, v, [], ""))
            sw = "".join(self.swatch(x) for x in o[2])
            extra = f"  {D}{o[3]}{R}" if o[3] else ""
            t = f"[ {o[1]}  ▾ ]"
            return f"{A if focused else ''}{t}{R}" + (" " + sw if sw else "") + extra, len(t) + (9 if sw else 0) + (len(o[3]) + 2 if o[3] else 0)
        note = f"  {D}(default {DEFAULTS[k]}){R}" if v != DEFAULTS[k] else ""
        t = f"[ {v} ]"
        return f"{A if focused else ''}{t}{R}{note}", len(t)

    def draw(self):
        cols, rows = os.get_terminal_size()
        D, A, M, R, O = self.sgr("DIM"), self.sgr("ACCENT"), self.sgr("MAIN", True), "\x1b[22;39m", self.sgr("OFF")
        out, self.hits = ["\x1b[?25l"], []
        put = lambda y, s: out.append(f"\x1b[{y + 1};1H\x1b[2K{s}")
        put(0, f" {M}music-viz settings{R}" + " " * max(1, cols - 47) + f"{D}Esc: back   Enter: change{R}")
        form_top, form_h = 2, max(3, rows - 9)
        # the rows of the form: a gap before each group but the first
        lines = []
        for i, (what, x) in enumerate(self.items):
            if what == "head" and i: lines.append(None)
            lines.append(i)
        at = lines.index(self.focus) if self.focus in lines else 0
        if at < self.top: self.top = max(0, at - (1 if at and lines[at - 1] is None else 0) - 1)
        if at >= self.top + form_h: self.top = at - form_h + 1
        self.top = max(0, min(self.top, len(lines) - form_h)) if len(lines) > form_h else 0
        LX = 4; VX = LX + 24
        for r in range(form_h):
            n = self.top + r
            if n >= len(lines) or lines[n] is None: put(form_top + r, ""); continue
            i = lines[n]; what, x = self.items[i]
            if what == "head":
                put(form_top + r, f"  {A}\x1b[1m{x}{R}"); continue
            f = FIELDS[x]; focused = i == self.focus
            mark = f"{M}›{R}" if focused else " "
            label = f"{M if focused else ''}{f[2]}{R}"
            val, vw = self.value_text(f, focused)
            put(form_top + r, f"  {mark} {label}\x1b[{VX}G{val}")
            self.hits.append((form_top + r, 0, cols, ("field", i)))
            if f[3] == "toggle": self.hits.append((form_top + r, VX - 1, VX + 4, ("set", i, "on"))); self.hits.append((form_top + r, VX + 6, VX + 12, ("set", i, "off")))
        if len(lines) > form_h:       # where in the list this is
            more_up, more_down = self.top > 0, self.top + form_h < len(lines)
            if more_up: out.append(f"\x1b[{form_top + 1};{cols - 1}H{D}▴{R}")
            if more_down: out.append(f"\x1b[{form_top + form_h};{cols - 1}H{D}▾{R}")
        # the explanation of the setting in focus (or a problem, or a question)
        y = form_top + form_h
        put(y, f"{O}{'─' * (cols - 2)}{R}")
        f = self.field()
        if self.asking: text = f"\x1b[1m{self.asking[0]}\x1b[22m  y: yes   n: no"
        elif self.message: text = self.message
        elif f: text = f"{f[2]}: {f[4]}"
        else: text = {"restart": "Saves your settings and restarts the panel, so that they count right away.",
                      "save": "Saves your settings. They count from the next time the panel starts.",
                      "file": "Opens the settings file in a text editor, for changing it by hand.",
                      "cancel": "Goes back to the panel without saving."}[self.buttons[self.focus - len(self.items)][1]]
        wrapped = textwrap.wrap(re.sub(r"\x1b\[[0-9;]*m", "", text), cols - 6) if not self.asking else [text]
        for n in range(4):
            line = wrapped[n] if n < len(wrapped) else ""
            colour = "\x1b[38;2;243;139;168m" if self.message and not self.asking else (D if not self.asking else "")
            put(y + 1 + n, f"   {colour}{line}{R}")
        # the buttons
        # the buttons, centred: 3 cells between them
        width = sum(len(t) + 4 for t, _ in self.buttons) + 3 * (len(self.buttons) - 1)
        bx, bline = max(0, (cols - width) // 2), ""
        for n, (text, act) in enumerate(self.buttons):
            on = self.focus == len(self.items) + n
            t = f"[ {text} ]"
            bline += (f"{M}\x1b[7m{t}\x1b[27m{R}" if on else f"{A}{t}{R}") + "   "
            self.hits.append((rows - 1, bx, bx + len(t), ("button", n)))
            bx += len(t) + 3
        put(rows - 1, " " * max(0, (cols - width) // 2) + bline)
        # an open selection box, over the form under its setting
        if self.menu:
            opts, hi, sc = self.menu
            i = self.focus; n = lines.index(i) - self.top
            w = max(1 + len(o[1]) + (len(o[3]) + 2 if o[3] else 0) + (2 * len(o[2]) + 2 if o[2] else 0) for o in opts) + 1
            w = min(w, cols - VX - 1)
            h = min(len(opts), max(3, rows - 4))
            y0 = form_top + n + 1
            if y0 + h + 2 > rows: y0 = max(1, rows - h - 2)
            sc = max(0, min(sc, len(opts) - h)); sc = min(sc, hi); sc = max(sc, hi - h + 1); self.menu[2] = sc
            x0 = VX - 1
            out.append(f"\x1b[{y0 + 1};{x0}H{A}┌{'─' * w}┐{R}")
            for r in range(h):
                o = opts[sc + r]; sel = sc + r == hi
                sw = "".join(self.swatch(x) for x in o[2])
                vis = 1 + len(o[1]) + (2 * len(o[2]) + 2 if o[2] else 0)
                if vis > w: body = f" {o[1]}"[:w]; vis = min(w, len(o[1]) + 1)
                else:      # (the description cut to what's left)
                    desc = o[3][:max(0, w - vis - 2)]
                    body = f" {o[1]}" + (f"  {sw}" if sw else "") + (f"  {D}{desc}{R}" if desc else "")
                    vis += len(desc) + 2 if desc else 0
                body = (f"\x1b[7m{body}\x1b[27m" if sel else body) + " " * max(0, w - vis)
                out.append(f"\x1b[{y0 + 2 + r};{x0}H{A}│{R}{M if sel else ''}{body}{R}{A}│{R}")
                self.hits.insert(0, (y0 + 1 + r, x0, x0 + w + 1, ("pick", sc + r)))
            out.append(f"\x1b[{y0 + h + 2};{x0}H{A}└{'─' * w}┘{R}")
        sys.stdout.write("".join(out)); sys.stdout.flush()

    # --- doing
    def changed(self):
        return self.values != self.saved

    def move(self, d):
        n = len(self.items) + len(self.buttons)
        self.focus = (self.focus + d) % n
        while self.focus < len(self.items) and self.items[self.focus][0] == "head": self.focus = (self.focus + d) % n
        self.message = ""

    def activate(self):
        f = self.field()
        if not f:
            return self.button(self.buttons[self.focus - len(self.items)][1])
        k, kind = f[1], f[3]
        if kind == "toggle": self.values[k] = "off" if self.values[k] == "on" else "on"
        elif kind in ("theme", "browser", "font"):
            opts = self.options(f)
            if kind == "font" and len(opts) == 1: return self.start_edit(f)       # (no fonts found: just a box)
            hi = next((n for n, o in enumerate(opts) if o[0] == self.values[k]), 0)
            self.menu = [opts, hi, 0]
        else: self.start_edit(f)

    def start_edit(self, f):
        t = self.values[f[1]]
        self.edit = [t, len(t)]; self.message = ""

    def finish_edit(self):
        f = self.field(); t = self.edit[0].strip()
        if f[3] in ("colors6", "colors2", "color"): t = re.sub(r"\s+", " ", t)
        if not t and f[1] in LOOK: self.values[f[1]] = ""; self.edit = None; return     # empty: the theme's again
        if not t: t = DEFAULTS[f[1]]
        if valid(f[1], t): self.values[f[1]] = t; self.edit = None; self.message = ""
        else:
            self.message = {"int": "That needs to be a whole number of pixels, such as 1008.",
                            "num": "That needs to be a number, such as 12 or 11.5.",
                            "opacity": "That needs to be a number from 0 to 1, such as 0.6.",
                            "color": "That needs to be a color written as # and six hex digits, such as #ff5ef1. Empty: the theme's.",
                            "colors6": "That needs six colors such as #5ef1ff, separated by spaces. Empty: the theme's.",
                            "colors2": "That needs two colors such as #bd5eff, separated by a space. Empty: the theme's.",
                            "font": "Type the name of a font, such as FiraCode Nerd Font.",
                            "text": "Names of sources, separated by spaces, such as spotify youtube tidal browser."}[f[3]]

    def pick(self, n):
        opts = self.menu[0]; f = self.field(); self.menu = None
        if opts[n][0] == "\0type": return self.start_edit(f)
        self.values[f[1]] = opts[n][0]

    def button(self, act):
        if act == "cancel":
            if self.changed(): self.asking = ("Throw away your changes?", 0)
            else: return 0
        elif act == "file":
            if self.changed(): self.asking = ("Throw away your changes, and edit the file instead?", 12)
            else: return 12
        else:
            write_config(config_text(self.values, self.look(), self.other))
            return 10 if act == "restart" else 11

    def key(self, k):
        """Returns an exit code when the form is done."""
        if self.asking:
            if k in ("y", "Y"): return self.asking[1]
            if k in ("n", "N", "esc"): self.asking = None
            return None
        if self.menu:
            opts, hi, _ = self.menu
            if k in ("up", "shift-tab"): self.menu[1] = (hi - 1) % len(opts)
            elif k in ("down", "tab"): self.menu[1] = (hi + 1) % len(opts)
            elif k == "pgup": self.menu[1] = max(0, hi - 8)
            elif k == "pgdn": self.menu[1] = min(len(opts) - 1, hi + 8)
            elif k == "enter": self.pick(hi)
            elif k == "esc": self.menu = None
            return None
        if self.edit is not None:
            t, cur = self.edit
            if k == "enter": self.finish_edit()
            elif k == "esc": self.edit = None; self.message = ""
            elif k == "backspace" and cur: self.edit = [t[:cur - 1] + t[cur:], cur - 1]
            elif k == "delete": self.edit = [t[:cur] + t[cur + 1:], cur]
            elif k == "left": self.edit[1] = max(0, cur - 1)
            elif k == "right": self.edit[1] = min(len(t), cur + 1)
            elif k == "home": self.edit[1] = 0
            elif k == "end": self.edit[1] = len(t)
            elif k == "ctrl-u": self.edit = ["", 0]
            elif len(k) == 1 and k.isprintable() and len(t) < 120: self.edit = [t[:cur] + k + t[cur:], cur + 1]
            return None
        if k in ("up", "shift-tab"): self.move(-1)
        elif k in ("down", "tab"): self.move(1)
        elif k in ("left", "right") and self.focus >= len(self.items): self.move(-1 if k == "left" else 1)
        elif k in ("left", "right") and self.field() and self.field()[3] == "toggle": self.activate()
        elif k in ("enter", " "): return self.activate()
        elif k in ("backspace", "delete") and self.field() and self.field()[1] in LOOK: self.values[self.field()[1]] = ""
        elif k == "esc": return self.button("cancel")
        elif k == "ctrl-s": return self.button("restart")
        return None

    def click(self, x, y, button):
        """A click at column x, row y (from 0)."""
        if self.asking: return None
        for row, a, b, what in self.hits:
            if row != y or not a <= x < b: continue
            if what[0] == "pick": self.pick(what[1]); return None
            if self.menu: break                       # outside the box: closes it
            if self.edit is not None: self.finish_edit()
            if self.edit is not None: return None     # (still something wrong with it)
            if what[0] == "button": self.focus = len(self.items) + what[1]; return self.button(self.buttons[what[1]][1])
            self.focus = what[1]; self.message = ""
            if what[0] == "set": self.values[FIELDS[self.items[what[1]][1]][1]] = what[2]; return None
            return self.activate()
        if self.menu: self.menu = None
        elif self.edit is not None: self.finish_edit()
        return None

    def right_click(self, x, y):
        """Backs out of what's open, like Esc: closes the box, stops typing, says no to a question. On a color: the
        theme's. With nothing open it does nothing: leaving is Esc, or Cancel."""
        if not self.menu and self.edit is None and not self.asking:
            for row, a, b, what in self.hits:
                if row == y and a <= x < b and what[0] == "field" and FIELDS[self.items[what[1]][1]][1] in LOOK:
                    self.focus = what[1]; self.values[FIELDS[self.items[what[1]][1]][1]] = ""; return None
        if self.menu or self.edit is not None or self.asking: return self.key("esc")
        return None                                   # (nothing open: it doesn't leave the settings)

    def scroll(self, d):
        if self.menu: self.menu[1] = max(0, min(len(self.menu[0]) - 1, self.menu[1] + d))
        else: self.move(d)

KEYS = {"\x1b[A": "up", "\x1b[B": "down", "\x1b[C": "right", "\x1b[D": "left", "\x1b[H": "home", "\x1b[F": "end",
        "\x1b[1~": "home", "\x1b[4~": "end", "\x1b[3~": "delete", "\x1b[5~": "pgup", "\x1b[6~": "pgdn", "\x1b[Z": "shift-tab",
        "\x1bOA": "up", "\x1bOB": "down", "\x1bOC": "right", "\x1bOD": "left", "\x1bOH": "home", "\x1bOF": "end",
        "\r": "enter", "\n": "enter", "\t": "tab", "\x7f": "backspace", "\x08": "backspace", "\x15": "ctrl-u",
        "\x13": "ctrl-s", "\x03": "esc", "\x1b": "esc"}

def events(data):
    """The keys and mouse presses in what the terminal sent."""
    i = 0
    while i < len(data):
        m = re.compile(r"\x1b\[<(\d+);(\d+);(\d+)([Mm])").match(data, i)
        if m:
            yield ("mouse", int(m.group(1)), int(m.group(2)) - 1, int(m.group(3)) - 1, m.group(4) == "M"); i = m.end(); continue
        m = re.compile(r"\x1b(\[[0-9;]*[A-Za-z~]|O[A-Z])").match(data, i)
        if m: yield ("key", KEYS.get(m.group(), "")); i = m.end(); continue
        ch = data[i]; i += 1
        yield ("key", KEYS.get(ch, ch))

def run():
    form = Form()
    fd = sys.stdin.fileno(); old = termios.tcgetattr(fd)
    sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[?1000h\x1b[?1006h\x1b[2J"); sys.stdout.flush()
    signal.signal(signal.SIGWINCH, lambda *a: (sys.stdout.write("\x1b[2J"), form.draw()))
    code = None
    try:
        tty.setraw(fd)
        while code is None:
            form.draw()
            try: data = os.read(fd, 4096).decode("utf-8", "replace")
            except InterruptedError: continue
            for e in events(data):
                if e[0] == "key": code = form.key(e[1])
                elif e[4]:
                    b, x, y = e[1], e[2], e[3]
                    if b in (64, 65): form.scroll(-1 if b == 64 else 1)
                    elif b == 0: code = form.click(x, y, b)
                    elif b == 2: code = form.right_click(x, y)
                if code is not None: break
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sys.stdout.write("\x1b[?1000l\x1b[?1006l\x1b[?25h\x1b[?1049l"); sys.stdout.flush()
    return code

def main(args):
    if args[:1] == ["--example"]:
        sys.stdout.write(config_text({k: ("" if k in LOOK else v) for k, v in DEFAULTS.items()}, DEFAULTS)); return 0
    if args[:1] == ["--ensure"]:
        if not os.path.exists(CONF):
            look = themes().get("default", ("", {}))[1]
            write_config(config_text({k: ("" if k in LOOK else v) for k, v in DEFAULTS.items()}, {**DEFAULTS, **look}))
        return 0
    if args: sys.exit(__doc__)
    return run()

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
