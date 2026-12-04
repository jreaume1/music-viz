#!/usr/bin/env python3
"""The settings screen: a form for ~/.config/music-viz/config, in the panel's window (settings.sh opens it in a tab).
Mouse or keyboard: up and down move between settings, Enter or a click changes one, Esc goes to the buttons, Tab to
the other open tab.
  settings.py              the form. Exit code: 0 leave, 10 saved and restart
  settings.py --example    prints a config with every setting at its default, explained (config.example)
  settings.py --ensure     writes that to your config if you have none yet"""
import base64
import json, os, re, select, shlex, shutil, signal, subprocess, sys, termios, textwrap, time, tty

HERE = os.path.dirname(os.path.realpath(__file__))
CONFDIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "music-viz")
CONF = os.path.join(CONFDIR, "config")
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "music-viz")
SHARE = next((d for d in (HERE, "/usr/share/music-viz") if os.path.isdir(os.path.join(d, "themes"))), HERE)
THEMEDIRS = [os.path.join(CONFDIR, "themes"), os.path.join(SHARE, "themes")]      # yours first, as in music-viz
MAC = sys.platform == "darwin"
HEX = r"#[0-9A-Fa-f]{6}"
LINE = "\u2500"
sys.path.insert(0, HERE)
import sources                                  # (noqa: it's beside this file, which -I leaves off the path)
import themekit
# the keys of an open list, on a bar of their own under it (KEYS_ABOVE: over it)
LIST_KEYS = " \u2191\u2193: choose  Enter: select  Esc: close "
THEME_KEYS = " \u2191\u2193: choose  Enter: select  Right click/Del: edit theme  Esc: close "
QUIT = "Quit without saving your changes?"
ACT = "\0act:"                                    # (the choices of what to do with a theme of yours)
CHECK_KEYS = " \u2191\u2193: choose  Left click: add/remove  Enter: add  Del: remove \n Shift+\u2191\u2193 or drag: change order  Esc: close "      # (two rows)
KEYS_ABOVE = False

# what music-viz starts with when neither the config nor the theme says otherwise (as in music-viz)
TOOLS = [("save", "Save as theme", "Saves the colors and the font shown here as a theme of yours, under a name you type. It's then in this list and in "
          "the theme menu under the visualizer."),
         ("share", "Share theme", "Copies the colors and the font shown here to the clipboard, as a short text to send to someone. It carries the colors and the font."),
         ("import", "Import theme", "Takes a theme someone shared: copy its text first, then choose this. Only its colors and font are taken, and you "
          "see them before it's saved.")]

DEFAULTS = {"width": "1008", "height": "490", "theme": "default", "font": "FiraCode Nerd Font", "font_size": "12",
            "opacity": "0.6", "browser": "default", "hints": "on", "background": "#202020", "foreground": "#dddddd",
            "main_color": "#ff5ef1", "accent_color": "#5ef1ff", "dim_color": "#78788c", "off_color": "#626271",
            "bar_colors": "#5ef1ff #5ea1ff #8a6bff #bd5eff #ff5ef1 #ff5e8a", "label_colors": "#bd5eff #5ef1ff",
            "hint_color": "#bd5eff", "album_color": "#5ea1ff", "playlist_color": "#8a6bff", "opacity_pinned": "same", "opacity_popped": "same", "opacity_full": "same", "opacity_tabs": "same",
            "layer_pinned": "below", "layer_popped": "above", "sources": "spotify soundcloud youtube elisa browser", "brand_colors": "on", "start_terminal": "off", "pin": "off"}
PLACES = (("off", "Off"), ("top-left", "Top left"), ("top-right", "Top right"), ("center", "Center"), ("bottom-left", "Bottom left"),
          ("bottom-right", "Bottom right"))
LAYERS = (("below", "Below other windows"), ("normal", "Like any window"), ("above", "Above other windows"))
RESTART = ("width", "height", "pin", "layer_pinned", "font", "browser")      # what only a restart of the panel applies
STEPPED = ("opacity", "opacity_opt")                # kinds Left, Right and the - + beside them step
if MAC: DEFAULTS["sources"] = "spotify soundcloud youtube music browser"      # (as sources.py)
LOOK = ("font", "font_size", "background", "foreground", "main_color", "accent_color", "dim_color", "off_color", "bar_colors", "label_colors",
        "hint_color", "album_color", "playlist_color")

# group, key, label, kind, explanation (shown under the form, and written above the setting in the config)
FIELDS = [
    ("Window", "width", "Width", "int",
     "How wide the panel's window is, in pixels. The record, the track details and the visualizer all scale to fit."),
    ("Window", "height", "Height", "int",
     "How tall the panel's window is, in pixels. The visualizer gets whatever height the record and the track details "
     "don't need."),
    ("Window", "pin", "Pin to", "pin",
     "Holds the panel at that place on your screen, below your other windows, with no title bar and not in the taskbar "
     "(on macOS, or Linux with KDE Plasma; the panel restarts to move there). Off: an ordinary window; a pin made with music-viz --pin "
     "stays."),
    ("Window", "start_terminal", "Open terminal on startup", "toggle",
     "On: the panel starts with a terminal tab open and shown, beside the Needle Drop player's tab. Off: it starts on "
     "the Needle Drop player."),
    ("See-through and stacking", "opacity_pinned", "Opacity pinned", "opacity_opt",
     "The background opacity while the panel is pinned in its place: same (as Background opacity), or 0 to 1. Left "
     "and Right, or - and +, change it."),
    ("See-through and stacking", "opacity_popped", "Opacity popped out", "opacity_opt",
     "The background opacity while the panel is popped out, and in windows of tabs dragged out of it: same (as "
     "Background opacity), or 0 to 1. Left and Right, or - and +, change it."),
    ("See-through and stacking", "opacity_full", "Opacity full screen", "opacity_opt",
     "The background opacity while a window of the panel is full screen or maximized: same, or 0 to 1."),
    ("See-through and stacking", "opacity_tabs", "Opacity in other tabs", "opacity_opt",
     "The background opacity while the panel shows a terminal or the settings: same, or 0 to 1."),
    ("See-through and stacking", "layer_pinned", "Pinned panel stays", "layer",
     "Where the pinned panel is among your other windows (KDE Plasma; counts after a restart)."),
    ("See-through and stacking", "layer_popped", "Popped out stays", "layer",
     "Where the panel is among your other windows while popped out (KDE Plasma; counts from the next pop out)."),
    ("Browser", "browser", "Browser", "browser",
     "The browser the panel opens: the Browser, SoundCloud and YouTube buttons under \"Nothing playing\" start it or "
     "bring it forward. \"Default browser\" is whichever one your system uses for links. Links for a song that's "
     "playing always open in the browser that plays it."),
    ("Browser", "hints", "Setup hints", "toggle",
     "A line under the track that suggests the music-viz browser script while YouTube or SoundCloud plays without it, "
     "or the Spicetify extension while Spotify plays without it. Clicking it opens a page that explains what they "
     "add. It goes away by itself once they're set up."),
    ("Sources", "sources", "Source buttons", "sources",
     "The buttons under \"Nothing playing\", in order. In the settings screen, Enter or a click opens a list to add, "
     "remove and reorder them; in the file, names separated by spaces. Web players you can add: spotify-web, "
     "apple-music, tidal, amazon-music, pandora, iheartradio. Your own go in ~/.config/music-viz/sources."),
    ("Sources", "brand_colors", "Brand colors", "toggle",
     "Each source's button and the source under the track in its own color: green for Spotify, orange for "
     "SoundCloud, red for YouTube. Off: in the theme's accent color, like the other buttons."),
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
if MAC: FIELDS = [f for f in FIELDS if f[3] != "layer"]      # (KWin's window rules)
GROUPS = {"Window": "", "See-through and stacking": "", "Look": "", "Browser": "", "Sources": "",
          "Colors": "Each one comes from the theme unless you set it here. Clear one to go back to the theme's."}

def valid(k, v):
    """As the launcher's valid(): whether music-viz takes v for k."""
    kind = next(f[3] for f in FIELDS if f[1] == k)
    return bool({
        "int": lambda: re.fullmatch(r"[1-9][0-9]{1,4}", v),
        "num": lambda: re.fullmatch(r"[0-9]+(\.[0-9]+)?", v) and float(v) > 0,
        "opacity": lambda: re.fullmatch(r"0(\.[0-9]+)?|1(\.0+)?", v),
        "opacity_opt": lambda: re.fullmatch(r"same|0(\.[0-9]+)?|1(\.0+)?", v),
        "layer": lambda: v in dict(LAYERS),
        "font": lambda: v.strip(),
        "theme": lambda: re.fullmatch(r"[A-Za-z0-9_-]+", v),
        "browser": lambda: re.fullmatch(r"default|auto|firefox|librewolf|zen|chrome|chromium|brave|edge|vivaldi|opera|safari|arc", v),
        "toggle": lambda: v in ("on", "off"),
        "pin": lambda: v in dict(PLACES),
        "sources": lambda: v == "" or re.fullmatch(r"[a-z0-9][a-z0-9_-]*(\s+[a-z0-9][a-z0-9_-]*)*", v),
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
            out[f[:-6]] = (themekit.tidy(first.lstrip("#")) if first.startswith("#") else "", read_settings(p)[0])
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

def kitty(*args):
    """kitten @ in the panel's window: what it said, or None without remote control (or if it failed)."""
    to = os.environ.get("KITTY_LISTEN_ON")
    if not to: return None
    try: r = subprocess.run(["kitten", "@", "--to", to, *args], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired): return None
    return r.stdout if r.returncode == 0 else None

def tabs_here():
    """([(id, title)], which is this one) of the tabs under this screen."""
    try:
        mine = int(os.environ["KITTY_WINDOW_ID"])
        for win in json.loads(kitty("ls") or "[]"):
            for n, tab in enumerate(win["tabs"]):
                if any(w["id"] == mine for w in tab["windows"]): return [(t["id"], t["title"]) for t in win["tabs"]], n
    except (KeyError, ValueError, TypeError): pass
    return [], 0

def show_in_panel(values, other):
    """Has the running panel take these settings on, as far as it can without a restart. False if it can't."""
    launcher = os.environ.get("MUSICVIZ_LAUNCHER")
    if not launcher or not os.environ.get("KITTY_LISTEN_ON"): return False
    path = os.path.join(CACHE, "preview-config")
    look = themes().get(values["theme"], ("", {}))[1]
    try:
        os.makedirs(CACHE, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f: f.write(config_text(values, {**DEFAULTS, **look}, other))
        return not subprocess.run(["bash", launcher, "--preview", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15).returncode
    except (OSError, subprocess.TimeoutExpired): return False

NUMBER = os.environ.get("MUSICVIZ_SETTINGS_NUMBER", "")        # " 2" and so on: another window's (tabguard.py)
TITLE, UNSAVED = f"music-viz settings{NUMBER}", f"settings{NUMBER} (unsaved)"      # this screen's tab (settings.sh looks for both)

REMOVED = os.path.join(CACHE, "sources-removed")

def removed():
    """The sources taken off in the list, the latest first."""
    try:
        with open(REMOVED, encoding="utf-8") as f: return f.read().split()
    except (OSError, UnicodeDecodeError): return []

def remember_removed(name):
    try:
        names = [name] + [n for n in removed() if n != name]
        os.makedirs(CACHE, exist_ok=True)
        with open(REMOVED, "w", encoding="utf-8") as f: f.write("\n".join(names[:50]) + "\n")
    except OSError: pass

def looked_at():
    """Whether this screen's tab is still the one shown (it loses the focus to other windows too)."""
    try:
        mine = int(os.environ["KITTY_WINDOW_ID"])
        return any(t["is_active"] and any(w["id"] == mine for w in t["windows"]) for o in json.loads(kitty("ls") or "[]") for t in o["tabs"])
    except (KeyError, ValueError, TypeError): return False

class Form:
    def __init__(self):
        self.themes, self.browsers, self.fonts = themes(), browsers(), fonts()
        got, self.other = read_settings(CONF)
        if got.get("browser") == "auto": got["browser"] = "default"
        self.values = {k: got.get(k, "" if k in LOOK else DEFAULTS[k]) for k in DEFAULTS}
        t = current_theme(self.values["theme"])
        if t in self.themes: self.values["theme"] = t
        self.saved = dict(self.values)
        self.started = dict(self.values)              # (as the panel has them until it restarts)
        self.flagged = False                          # tabguard.py told of unsaved changes (flag)
        self.began = {k: self.shown(k) for k in ("main_color", "accent_color", "dim_color", "off_color")}
        self.c = panel_colors()
        self.panel = dict(self.c)                     # (as the panel has them: see preview)
        self.items = []                               # ("head", group) or ("field", index into FIELDS)
        group = None
        for i, f in enumerate(FIELDS):
            if f[0] != group: group = f[0]; self.items.append(("head", group))
            self.items.append(("field", i))
        self.items += [("head", "Your themes")] + [("tool", n) for n in range(len(TOOLS))]
        self.buttons = [("Save", "save"), ("Edit the file", "file"), ("Reset to defaults", "reset"), ("Cancel", "cancel")]
        self.focus = 1                                # an item, or len(items) + n for button n
        self.back = 1                                 # the setting Esc left for the buttons
        self.top = 0                                  # first row of the form shown
        self.edit = None                              # [text, cursor] while typing in a box
        self.renaming = ""                            # the theme of yours whose new name is being typed
        self.describing = ""                          # ... or whose description is
        self.sliding = False                          # something doesn't fit, and moves: drawn again and again
        self.since, self.moving = {}, set()           # when each moving text started; the ones in this drawing
        self.menu = None                              # [options [(value, text, swatches)], highlighted, scroll] while open
        self.hidden = False                           # the question gone for a moment (see click)
        self.menu_box = (0, 0, 0, 0)                  # where it's drawn, with its keys: left, top, right, bottom
        self.dragged, self.pressed, self.moved = "", 0, False      # the source held by the mouse, its row, whether it's been dragged
        self.message = ""                             # a problem to show instead of the explanation
        self.asking = None                            # what to do on y, while asking whether to throw changes away
        self.picker = None                            # the color picker while open
        self.note = ""                                # how something went, instead of the explanation
        self.hits = []
        self.hover = None                             # what the mouse is on: it's underlined
        self.answer = "n"                             # the answer to a question that the keys are on
        self.previewed = None                         # the unsaved settings the panel is showing
        self.titled = None                            # the tab's name, as last set
        self.demoed = ""                              # the opacity this window is showing off (demo)
        self.tried = ""                               # the opacity setting changed last, and not saved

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
        if k == "sources":                        # the ones chosen, in button order, then the rest
            known, on = sources.every(), self.values[k].split()
            opts = []
            off = [n for n in removed() if n in known and n not in on]      # taken off lately: first of the rest
            for n in list(dict.fromkeys(on + off + list(known))):
                src = known.get(n)
                note = "not found" if src is None else "" if sources.installed(src) else "not installed"
                opts.append((n, ("[x] " if n in on else "[ ] ") + ((src or {}).get("name") or n.title()), [], note))
            return opts
        if k == "theme":
            return [(n, n, [d[1].get(x, DEFAULTS[x]) for x in ("background", "main_color", "accent_color", "dim_color")],
                     d[0]) for n, d in self.themes.items()]
        if k == "pin": return [(v, n, [], "") for v, n in PLACES]
        if f[3] == "layer": return [(v, n, [], "") for v, n in LAYERS]
        if k == "browser":
            bs = self.browsers or [("firefox", "Firefox")]
            opts = [("default", f"Default browser ({bs[0][1]})", [], "")] + [(b, n, [], "") for b, n in bs]
            if self.values[k] not in [o[0] for o in opts]: opts.append((self.values[k], self.values[k].title() + " (not found)", [], ""))
            return opts
        if k == "font":
            opts = [(n, n, [], "") for n in self.fonts]
            now = self.shown(k)
            if now not in self.fonts: opts.insert(0, (now, now, [], "not found" if self.fonts else ""))
            return opts + [("\0type", "Type a name...", [], "")]
        return []

    # --- drawing
    def demo(self):
        """On an opacity's row, this window shows that opacity as it's changed (tabguard.py sees to it), and goes on
        showing the one changed last until it's saved or thrown away. The escape code that says so, "" if it already
        knows."""
        f, value = self.field(), ""
        on = f[1] if f and f[3] in STEPPED else ""
        if on and self.values[on] != self.saved[on]: self.tried = on
        if self.tried and self.values[self.tried] == self.saved[self.tried]: self.tried = ""      # saved, or put back
        if k := on or self.tried:
            value = self.values[k]
            if value == "same": value = self.values["opacity"] or self.shown("opacity")
            if not valid("opacity", value): value = ""
        if value == self.demoed: return ""
        self.demoed = value
        return "\x1b]1337;SetUserVar=music_viz_opacity" + (f"={base64.b64encode(value.encode()).decode()}" if value else "") + "\x07"

    def flag(self):
        """tabguard.py told whether there are changes not saved: it asks about them before the panel closes. The
        escape code that says so, "" if it already knows."""
        now = self.changed()
        if now == self.flagged: return ""
        self.flagged = now
        return "\x1b]1337;SetUserVar=music_viz_unsaved" + ("=MQ==" if now else "") + "\x07"

    def save_and_quit(self):
        """Asked for as the panel closes (tabguard.py). Something typed that's wrong: it stays, to be put right."""
        self.asking = self.menu = None
        if self.picker: self.picked("cancel")
        if self.edit is not None: self.finish_edit()
        if self.edit is not None: return None
        write_config(config_text(self.values, self.look(), self.other)); self.saved = dict(self.values)
        return 11

    def preview(self):
        """This screen in the colors being edited, where they're no longer the ones it opened with."""
        for k, name in (("main_color", "MAIN"), ("accent_color", "ACCENT"), ("dim_color", "DIM"), ("off_color", "OFF")):
            v = self.shown(k)
            self.c[name] = ";".join(map(str, rgb(v))) if v != self.began[k] and re.fullmatch(HEX, v) else self.panel[name]

    def under(self, what, text):
        """text, underlined in the accent color while the mouse is on what."""
        if self.hover != what: return text
        return f"\x1b[4m\x1b[58:2::{self.c['ACCENT'].replace(';', ':')}m{text}\x1b[24m\x1b[59m"

    def motion(self, x, y):
        """The mouse is at x, y with no button held. True if what it's on changed."""
        if self.picker and self.picker.inside(x, y): hits = self.picker.hits
        else: hits = [h for h in self.hits if h[3][0] == ("answer" if self.asking else "pick" if self.menu else h[3][0])]
        on = next((what for row, a, b, what in hits if row == y and a <= x < b and what[0] != "set"), None)
        if self.picker and self.picker.inside(x, y) and on and on[0] not in themekit.BUTTONS + ("hex",): on = None
        changed, self.hover = on != self.hover, on
        return changed
    def sgr(self, name, bold=False):
        return f"\x1b[{'1;' if bold else '22;'}38;2;{self.c[name]}m"

    def swatch(self, h):
        return f"\x1b[38;2;{';'.join(map(str, rgb(h)))}m██\x1b[39m" if re.fullmatch(HEX, h) else "  "

    def phase(self, over, what):
        """0..over by the clock, there and back, resting at each end: how far something too long (what) has moved
        since it started to, from its beginning."""
        self.sliding = True; rest = 9; self.moving.add(what)
        p = int((time.monotonic() - self.since.setdefault(what, time.monotonic())) * 6) % (2 * (over + rest))
        return 0 if p < rest else p - rest if p < rest + over else over if p < 2 * rest + over else over - (p - 2 * rest - over)

    def slide(self, text, room, chosen):
        """text, or when it's longer than room: if it's on the chosen row, the part of it showing now (all of it comes
        by, as in the panel), else its start."""
        if len(text) <= room: return text
        if room < 4: return text[:max(0, room)]
        if not chosen: return text[:room - 1] + "\u2026"
        at = self.phase(len(text) - room, text)
        return text[at:at + room]

    def box(self, room):
        """The text being typed, with its cursor: the part around it when it's longer than room. (text, its width)"""
        t, cur = self.edit; box = t + " "
        first = max(0, min(cur - room + 1, len(box) - room)); box, cur = box[first:first + max(4, room)], cur - first
        M, R = self.sgr("MAIN", True), "\x1b[22;39m"
        return f"{M}[ {R}{box[:cur]}\x1b[7m{box[cur]}\x1b[27m{box[cur + 1:]}{M} ]{R}", len(box) + 4

    def value_text(self, f, focused):
        """(text with colors, its width) of a setting's value."""
        k, kind, v = f[1], f[3], self.values[f[1]]
        D, A, M, R = self.sgr("DIM"), self.sgr("ACCENT"), self.sgr("MAIN", True), "\x1b[22;39m"
        if self.edit is not None and focused:
            if not self.renaming and not self.describing: return self.box(os.get_terminal_size().columns - 32 - 5)
            count = f"  {len(self.edit[0])}/{self.limit()}"
            text, width = self.box(os.get_terminal_size().columns - 32 - 5 - len(count))
            return text + f"{D}{count}{R}", width + len(count)
        if kind == "toggle":
            on = v == "on"
            a = (f"{A}● On{R}", f"{D}○ Off{R}") if on else (f"{D}○ On{R}", f"{A}● Off{R}")
            return f"{a[0]}    {a[1]}", 12
        if kind in ("color", "colors6", "colors2"):
            cols = self.shown(k).split()
            sw = " ".join(self.swatch(x) for x in cols)
            said = " ".join(cols) + ("" if v else "  (from the theme)")
            said = self.slide(said, os.get_terminal_size().columns - 32 - 1 - (len(cols) * 3 - 1) - 2, focused)
            return sw + (f"  {said}" if v else f"  {D}{said}{R}"), len(cols) * 3 - 1 + 2 + len(said)
        if kind == "sources":
            names = ", ".join(o[1][4:] for o in self.options(f) if o[1].startswith("[x]"))
            room = max(12, os.get_terminal_size().columns - 40)
            t = f"[ {self.slide(names, room, focused)}  \u25be ]"
            return f"{A if focused else ''}{t}{R}", len(t)
        theirs = k in LOOK and not v and kind not in ("color", "colors6", "colors2")      # (a font or size not set here)
        if theirs: v = self.shown(k)
        if kind in ("theme", "browser", "font", "pin", "layer"):
            o = next((o for o in self.options(f) if o[0] == v), (v, v, [], ""))
            sw = "".join(self.swatch(x) for x in o[2])
            if theirs: o = (o[0], o[1], o[2], "(from the theme)")
            t = f"[ {o[1]}  ▾ ]"; used = len(t) + (9 if sw else 0)
            said = self.slide(o[3], os.get_terminal_size().columns - 32 - 1 - used - 2, focused) if o[3] else ""
            extra = f"  {D}{said}{R}" if said else ""
            return f"{A if focused else ''}{t}{R}" + (" " + sw if sw else "") + extra, used + (len(said) + 2 if said else 0)
        note = f"  {D}(from the theme){R}" if theirs else f"  {D}(default {DEFAULTS[k]}){R}" if v != DEFAULTS[k] else ""
        t = f"[ {v} ]"
        if kind in STEPPED: note = ""                 # (after the - and + beside it: draw)
        return f"{A if focused else ''}{t}{R}{note}", len(t)

    def draw(self):
        cols, rows = os.get_terminal_size()
        self.preview(); self.sliding = False
        self.since = {k: t for k, t in self.since.items() if k in self.moving}; self.moving = set()      # (gone: from the start again)
        D, A, M, R, O = self.sgr("DIM"), self.sgr("ACCENT"), self.sgr("MAIN", True), "\x1b[22;39m", self.sgr("OFF")
        out, self.hits = ["\x1b[?25l", self.demo(), self.flag()], []
        put = lambda y, s: out.append(f"\x1b[{y + 1};1H\x1b[2K{s}")
        hint = "Enter: choose   Tab: switch tabs   Esc: leave" if self.focus >= len(self.items) else "Enter: change   Tab: switch tabs   Esc: save, edit, reset, or cancel"
        if self.menu or self.picker or self.asking: hint = ""      # (those say their own keys)
        put(0, f" {M}music-viz settings{R}" + " " * max(1, cols - 21 - len(hint)) + f"{D}{hint}{R}")
        form_top, form_h = 2, max(3, rows - 9)
        put(1, "")
        if rows > 11: put(rows - 2, "")               # (the blank lines too: a closed box can have been over them)
        # the rows of the form: a gap before each group but the first
        lines = []
        for i, (what, x) in enumerate(self.items):
            if what == "head" and i: lines.append(None)
            lines.append(i)
        at = lines.index(self.focus) if self.focus in lines else 0
        if at < self.top: self.top = max(0, at - (1 if at and lines[at - 1] is None else 0) - 1)
        if at >= self.top + form_h: self.top = at - form_h + 1
        self.top = max(0, min(self.top, len(lines) - form_h)) if len(lines) > form_h else 0
        LX = 4; VX = LX + 28
        for r in range(form_h):
            n = self.top + r
            if n >= len(lines) or lines[n] is None: put(form_top + r, ""); continue
            i = lines[n]; what, x = self.items[i]
            if what == "head":
                put(form_top + r, f"  {A}\x1b[1m{x}{R}"); continue
            if what == "tool":
                focused = i == self.focus; mark = f"{M}›{R}" if focused else " "
                if self.edit is not None and focused:
                    said = "Description: " if self.describing else "Name: "
                    count = f"  {len(self.edit[0])}/{self.limit()}"
                    body = said + self.box(cols - VX - 5 - len(said) - len(count))[0] + f"{D}{count}{R}"
                else: body = f"{M if focused else A}{self.under(('field', i), f'[ {TOOLS[x][1]} ]')}{R}"
                put(form_top + r, f"  {mark} \x1b[{VX}G{body}")
                self.hits.append((form_top + r, 0, cols, ("field", i))); continue
            f = FIELDS[x]; focused = i == self.focus
            mark = f"{M}›{R}" if focused else " "
            label = f"{M if focused else ''}{self.under(('field', i), f[2])}{R}"
            val, vw = self.value_text(f, focused)
            put(form_top + r, f"  {mark} {label}\x1b[{VX}G{val}")
            self.hits.append((form_top + r, 0, cols, ("field", i)))
            if f[3] in STEPPED and not (self.edit is not None and focused):
                at = VX + 12                          # beside the value, in a column: down, up; then what it is by default
                said = f"  {D}(default {DEFAULTS[f[1]]}){R}" if self.values[f[1]] != DEFAULTS[f[1]] else ""
                out.append(f"\x1b[{form_top + r + 1};{at}H{A}{self.under(('step', i, -1), '[-]')} {self.under(('step', i, 1), '[+]')}{R}{said}")
                self.hits[:0] = [(form_top + r, at - 1, at + 2, ("step", i, -1)), (form_top + r, at + 3, at + 6, ("step", i, 1))]
            if f[3] == "toggle": self.hits.append((form_top + r, VX - 1, VX + 4, ("set", i, "on"))); self.hits.append((form_top + r, VX + 6, VX + 12, ("set", i, "off")))
        if len(lines) > form_h:       # where in the list this is
            more_up, more_down = self.top > 0, self.top + form_h < len(lines)
            if more_up: out.append(f"\x1b[{form_top + 1};{cols - 1}H{D}▴{R}")
            if more_down: out.append(f"\x1b[{form_top + form_h};{cols - 1}H{D}▾{R}")
        # the explanation of the setting in focus (or a problem, or a question)
        y = form_top + form_h
        put(y, f"{O}{'─' * (cols - 2)}{R}")
        f = self.field()
        tool = self.tool()
        if self.asking:
            asked = f"\x1b[1m{self.asking[0]}\x1b[22m  "
            def choice(a, label):
                t = self.under(("answer", a), label)
                return f"{M}\x1b[7m{t}\x1b[27m{R}" if self.answer == a else f"{A}{t}{R}"
            text = f"{asked}{choice('y', '[ y: yes ]')}   {choice('n', '[ n: no ]')}"
            plain = lambda t: len(re.sub(r"\x1b\[[0-9;:]*m", "", t))      # (:  the underline's color)
            pad = max(0, (cols - plain(text)) // 2)       # the question and its answers, in the middle
            at = pad + plain(asked)
            self.hits += [(y + 3, at, at + 10, ("answer", "y")), (y + 3, at + 13, at + 22, ("answer", "n"))]
        elif self.message: text = self.message
        elif self.note: text = self.note
        elif tool: text = f"{TOOLS[tool[0]][1]}: {TOOLS[tool[0]][2]}"
        elif f: text = f"{f[2]}: {f[4]}" + (f" Del or a right click on this setting: reset {'the color' if f[3].startswith('color') else 'it'} back to the default (from the theme)." if f[1] in LOOK else "")
        else: text = {"save": "Saves your settings. Most count right away; if one needs the panel restarted, it asks whether to now.",
                      "reset": "Puts every setting back to its default. Nothing changes until you save, and your own themes stay.",
                      "file": "Opens the settings file in a text editor, for changing it by hand. Closing the editor brings you back here.",
                      "cancel": "Goes back to the panel without saving."}[self.buttons[self.focus - len(self.items)][1]]
        wrapped = textwrap.wrap(re.sub(r"\x1b\[[0-9;]*m", "", text), cols - 6) if not self.asking else ["", "", text]      # (a question: halfway down to the buttons)
        first = self.phase(len(wrapped) - 4, text) if len(wrapped) > 4 else 0      # (a longer one goes by, line by line)
        for n in range(4):
            line = wrapped[first + n] if first + n < len(wrapped) and not (self.asking and self.hidden) else ""
            colour = "\x1b[38;2;243;139;168m" if self.message and not self.asking else ("\x1b[38;2;255;255;255m" if not self.asking else "")
            put(y + 1 + n, f"{' ' * (pad if self.asking else 3)}{colour}{line}{R}")
        # the buttons
        # the buttons, centred: 3 cells between them
        width = sum(len(t) + 4 for t, _ in self.buttons) + 3 * (len(self.buttons) - 1)
        bx, bline = max(0, (cols - width) // 2), ""
        for n, (text, act) in enumerate(self.buttons):
            on = self.focus == len(self.items) + n and not self.asking      # (a question: only its answer is lit)
            t = f"[ {text} ]"; shown = self.under(("button", n), t)
            bline += (f"{M}\x1b[7m{shown}\x1b[27m{R}" if on else f"{A}{shown}{R}") + "   "
            self.hits.append((rows - 1, bx, bx + len(t), ("button", n)))
            bx += len(t) + 3
        put(rows - 1, " " * max(0, (cols - width) // 2) + bline)
        # an open selection box, over the form under its setting
        if self.menu:
            opts, hi, sc = self.menu
            i = self.focus; n = lines.index(i) - self.top
            nw = max((len(o[1]) for o in opts if o[2]), default=0)      # names as wide as each other: colors in line
            w = max(1 + max(len(o[1]), nw if o[2] else 0) + (len(o[3]) + 2 if o[3] else 0) + (2 * len(o[2]) + 2 if o[2] else 0) for o in opts) + 1
            checks = FIELDS[self.items[i][1]][3] == "sources"
            keys = (CHECK_KEYS if checks else THEME_KEYS if FIELDS[self.items[i][1]][3] == "theme" and not opts[0][0].startswith(ACT) else LIST_KEYS).split("\n")
            w = max(w, max(map(len, keys)) - 2)                    # (the bar: as wide as the box with its sides)
            w = min(w, cols - VX - 1)
            under = len(keys) - 1                     # (rows of the bar past its first)
            h = min(len(opts), max(3, rows - 6 - under))      # (with its bar: never over the buttons, nor the blank line above them)
            y0 = form_top + n + 1
            if y0 + h + 3 + under > rows - 2: y0 = max(1, rows - h - 5 - under)
            if y0 + h + 3 + under > y:       # over the explanation: that isn't drawn, rather than showing in pieces around the box
                out += [f"\x1b[{r + 1};1H\x1b[2K" for r in range(y, y + 5)]
            bar = y0 if KEYS_ABOVE else y0 + h + 2
            if KEYS_ABOVE: y0 += len(keys)
            sc = max(0, min(sc, len(opts) - h)); sc = min(sc, hi); sc = max(sc, hi - h + 1); self.menu[2] = sc
            x0 = VX - 1
            self.menu_box = (x0 - 1, min(y0, bar), x0 + w + 1, max(y0 + h + 2, bar + len(keys)))
            out.append(f"\x1b[{y0 + 1};{x0}H{A}┌{'─' * w}┐{R}\x1b[K")      # (\x1b[K: nothing left showing beside it)
            for r in range(h):
                o = opts[sc + r]; sel = sc + r == hi
                sw = "".join(self.swatch(x) for x in o[2])
                name = f"{o[1]:<{nw}}" if o[2] else o[1]
                vis = 1 + len(name) + (2 * len(o[2]) + 2 if o[2] else 0)
                if vis > w: body = f" {o[1]}"[:w]; vis = min(w, len(o[1]) + 1)
                else:      # (the description cut to what's left)
                    desc = self.slide(o[3], max(0, w - vis - 2), sel)
                    body = f" {self.under(('pick', sc + r), name)}" + (f"  {sw}" if sw else "") + (f"  {D}{desc}{R}" if desc else "")
                    vis += len(desc) + 2 if desc else 0
                if sel and sw:      # only the name is highlighted: reversed, the gaps around the colors turn into light boxes
                    head = f" {self.under(('pick', sc + r), name)}"
                    body = f"\x1b[7m{head} \x1b[27m" + body[len(head) + 1:]
                elif sel: body = f"\x1b[7m{body}\x1b[27m"
                body += " " * max(0, w - vis)
                out.append(f"\x1b[{y0 + 2 + r};{x0}H{A}│{R}{M if sel else ''}{body}{R}{A}│{R}\x1b[K")
                self.hits.insert(0, (y0 + 1 + r, x0, x0 + w, ("pick", sc + r)))      # (not on the box's sides)
            out.append(f"\x1b[{y0 + h + 2};{x0}H{A}└{'─' * w}┘{R}\x1b[K")
            if self.message: keys = [self.message] + [""] * under      # (the explanation's place may be under the box)
            out += [f"\x1b[{bar + 1 + n};{x0}H{themekit.keys_bar(M, line, w + 2)}\x1b[K" for n, line in enumerate(keys)]
        if self.picker:
            out += [f"\x1b[{r + 1};1H\x1b[2K" for r in range(y, y + 5)]      # (no explanation, in pieces around it)
            out.append(self.picker.draw(cols, rows, A, M, D, self.under))
        sys.stdout.write("\x1b[?2026h" + "".join(out) + "\x1b[?2026l"); sys.stdout.flush()      # (shown all at once)

    # --- doing
    def changed(self):
        return self.values != self.saved

    def move(self, d):
        n = len(self.items) + len(self.buttons)
        self.focus = (self.focus + d) % n
        while self.focus < len(self.items) and self.items[self.focus][0] == "head": self.focus = (self.focus + d) % n
        self.message = self.note = ""

    def release(self):
        """Off the buttons: back to the setting that was in focus."""
        if self.focus >= len(self.items): self.focus = self.back

    def step(self, d, around=False):
        """Up or down in the settings: from the first to the last and back with the keyboard (around), while scrolling
        stops there (Esc goes to the buttons). Up from the buttons: back to where you were."""
        first = next(n for n, it in enumerate(self.items) if it[0] != "head")
        if self.focus >= len(self.items):
            if d < 0: self.focus = self.back; self.message = self.note = ""
        elif self.focus < len(self.items) - 1 if d > 0 else self.focus > first: self.move(d)
        elif around: self.focus = first if d > 0 else len(self.items) - 1; self.message = self.note = ""

    def tool(self):
        """(n,) of the theme button in focus, or None."""
        if self.focus < len(self.items) and self.items[self.focus][0] == "tool": return (self.items[self.focus][1],)
        return None

    def other_tab(self, d):
        """Tab: on to the next open tab (Shift+Tab: the one before). This screen stays as it is."""
        found, here = tabs_here()
        if len(found) > 1: kitty("focus-tab", "--match", f"id:{found[(here + d) % len(found)][0]}")

    # --- the panel in the settings not saved yet, while another tab is looked at
    def sync_preview(self):
        """Left for another tab: the panel shows the settings as they are here, and says that they aren't saved."""
        want = dict(self.values) if self.changed() else None
        if want == self.previewed: return
        if show_in_panel(want or self.saved, self.other): self.previewed = want

    def retitle(self, title=None):
        """The tab says so while there are changes that aren't saved: seen from the player too."""
        title = title or (UNSAVED if self.changed() else TITLE); mine = os.environ.get("KITTY_WINDOW_ID")
        if title == self.titled or not mine: return
        kitty("set-tab-title", "--match", f"window_id:{mine}", title); self.titled = title

    def end_preview(self):
        """The panel back in the saved settings."""
        if self.previewed is not None: show_in_panel(self.saved, self.other); self.previewed = None

    def nudge(self, d):
        """A step of an opacity, 0.05 at a time. One that can be "same" gets there past 1."""
        f = self.field(); k = f[1]; self.message = self.note = ""
        v = self.shown(k)
        if v == "same":
            if d > 0: return
            v = 20                                    # (down from same: from 1)
        else: v = round(float(v) * 20) + d
        if f[3] == "opacity_opt" and (v > 20 or self.values[k] == "same"): self.values[k] = "same" if v > 20 else "1"; return
        self.values[k] = f"{max(0, min(20, v)) / 20:g}"

    def activate(self):
        f = self.field(); tool = self.tool(); self.note = ""
        if tool: return self.use_tool(TOOLS[tool[0]][0])
        if not f:
            return self.button(self.buttons[self.focus - len(self.items)][1])
        k, kind = f[1], f[3]
        if kind == "toggle": self.values[k] = "off" if self.values[k] == "on" else "on"
        elif kind in ("theme", "browser", "font", "pin", "layer", "sources"):
            opts = self.options(f)
            if kind == "font" and len(opts) == 1: return self.start_edit(f)       # (no fonts found: just a box)
            hi = next((n for n, o in enumerate(opts) if o[0] == self.shown(k)), 0)
            self.menu = [opts, hi, 0]
        elif kind in ("color", "colors6", "colors2"):
            self.message = ""; self.picker = themekit.Picker(k, f[2], self.shown(k).split())
            self.picker.was = self.values[k]
        else: self.start_edit(f)

    # --- themes
    def colors_shown(self):
        return {k: self.shown(k) for k in themekit.KEYS}

    def blink(self):
        """The explanation's place empty for a moment, so that the same message shown again is noticed."""
        self.note = " "; self.draw(); time.sleep(0.15)

    def use_tool(self, which):
        self.message = ""
        if which == "save": self.edit = ["", 0]; return
        if which == "share":
            self.blink()                                  # (chosen again: the message is seen to come anew)
            name = self.values["theme"]; text = themekit.text_of(name, self.colors_shown(), self.about(name))
            if themekit.clipboard(text) is not None: self.note = f"Copied the theme \"{name}\". Paste it wherever you're sharing it; Import theme takes it in."
            else:
                path = os.path.join(os.path.expanduser("~"), name + ".theme")
                try:
                    with open(path, "x", encoding="utf-8") as h: h.write(text)
                    self.note = f"Couldn't use the clipboard, so the theme is in {path}."
                except OSError: self.message = "Couldn't use the clipboard, or write the theme to your home folder."
            return
        got = themekit.clipboard()
        name, colors = themekit.parse(got or "")
        if not colors: self.message = "There's no theme on the clipboard. Copy a shared theme's text, then try again."; return
        name = self.free(name)
        mine = os.path.exists(os.path.join(CONFDIR, "themes", name + ".theme"))
        sw = "".join(self.swatch(c) for k in ("background", "main_color", "accent_color", "dim_color") for c in colors.get(k, "").split())
        font = colors.get("font", "")
        if font: sw += f"  {font}" + (" (not installed!)" if self.fonts and font not in self.fonts else "")
        self.asking = (f"{'Replace your' if mine else 'Import the'} theme \"{name}\"? {sw}\x1b[39m", lambda: self.store(name, colors, themekit.about_of((got or "").strip()))); self.answer = "y"

    def own(self, name): return os.path.join(CONFDIR, "themes", name + ".theme")

    def theme_actions(self, name):
        """What to do with a theme of yours: a little list in the themes' place."""
        if not os.path.isfile(self.own(name)): self.message = f"\"{name}\" is built in: only yours can change."; return
        self.menu = [[(ACT + what + ":" + name, f"{text} \"{name}\"" if what != "back" else text, [], "")
                      for what, text in (("rename", "Rename"), ("about", "Edit the description of"), ("delete", "Delete"), ("back", "Back"))], 0, 0]
        self.message = ""

    def themes_again(self, name):
        """Back from that to the list of themes, on name."""
        self.menu = None; self.activate()
        self.menu[1] = next((n for n, o in enumerate(self.menu[0]) if o[0] == name), 0)

    def act(self, choice):
        what, name = choice[len(ACT):].split(":", 1)
        if what == "back": return self.themes_again(name)
        if what == "delete": return self.ask_delete(name)
        if what == "about": self.menu = None; return self.describe(name)
        self.menu = None; self.renaming = name; self.edit = [name, len(name)]; self.message = ""
        self.note = f"Type a new name for \"{name}\" (up to {themekit.NAME_MAX} characters), then Enter. Esc leaves it."

    def rename_theme(self, typed):
        old, new = self.renaming, themekit.slug(typed)
        if not new: self.message = "Type a name for the theme, with letters or numbers."; return
        new = self.free(new)
        if new != old:
            if os.path.exists(self.own(new)): self.message = f"You already have a theme called \"{new}\"."; return
            try:
                with open(self.own(old), encoding="utf-8") as h: text = h.read()
                text = re.sub(rf"(?m)^# name: .*$", f"# name: {new}", text)
                text = text.replace(f"# {old}: a Needle Drop theme", f"# {new}: a Needle Drop theme", 1)
                with open(self.own(new), "x", encoding="utf-8") as h: h.write(text)
                os.remove(self.own(old))
            except (OSError, UnicodeDecodeError): self.message = "Couldn't rename the theme."; return
        self.edit = None; self.renaming = ""; self.message = ""; self.themes = themes()
        if self.values["theme"] == old and old not in self.themes: self.values["theme"] = new
        self.note = f"Renamed to \"{new}\"." + (" Save to keep it chosen." if self.changed() else "")

    def ask_delete(self, name):
        """Asks before a theme of yours is deleted: it's gone then."""
        self.menu = None
        self.asking = (f"Delete your theme \"{name}\" for good?", lambda: self.delete_theme(name)); self.answer = "y"

    def delete_theme(self, name):
        try: os.remove(self.own(name))
        except OSError: self.message = "Couldn't delete the theme."; return
        self.themes = themes(); self.note = f"Theme \"{name}\" deleted."
        if self.values["theme"] == name and name not in self.themes:      # (a built-in one of that name shows again)
            self.values["theme"] = "default"; self.note += " The default theme is chosen now. Save to keep that."

    def free(self, name):
        """name, or one that doesn't hide a built-in theme."""
        return name + "-custom" if os.path.isfile(os.path.join(SHARE, "themes", name + ".theme")) else name

    def about(self, name):
        """The description of a theme of yours, as it was set ("": none)."""
        try:
            with open(self.own(name), encoding="utf-8") as h: return themekit.about_of(h.read(4000))
        except (OSError, UnicodeDecodeError): return ""

    def store(self, name, colors, about=""):
        """Writes a theme of yours and chooses it here; it counts once the settings are saved."""
        d = os.path.join(CONFDIR, "themes")
        try:
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, name + ".theme"), "w", encoding="utf-8") as h: h.write(themekit.text_of(name, colors, about))
        except OSError: self.message = "Couldn't write the theme."; return
        self.themes = themes(); self.values["theme"] = name
        for k in themekit.KEYS:                           # (the theme's, now; a font it doesn't name stays yours)
            if k in themekit.COUNT or k in colors: self.values[k] = ""
        self.note = f"Theme \"{name}\" saved and chosen. Save to see it."

    def save_as(self, typed):
        name = themekit.slug(typed)
        if not name: self.message = "Type a name for the theme, with letters or numbers."; return
        name = self.free(name); colors = self.colors_shown(); self.edit = None; self.message = ""
        about = self.about(name)                          # (replaced: it keeps its description, to change or not)
        def keep():
            self.store(name, colors, about)
            if not self.message: self.describe(name)
        if os.path.exists(os.path.join(CONFDIR, "themes", name + ".theme")):
            self.asking = (f"Replace your theme \"{name}\"?", keep)
        else: keep()

    def describe(self, name):
        """A box for the description of a theme of yours, shown beside it in the theme list."""
        t = self.about(name); self.describing = name; self.edit = [t, len(t)]; self.message = ""
        self.note = f"Describe \"{name}\" in up to {themekit.ABOUT_MAX} characters, then Enter (empty: none). Esc leaves it as it is."

    def set_about(self, typed):
        name = self.describing
        try:
            with open(self.own(name), encoding="utf-8") as h: lines = h.read().split("\n")
            if lines and lines[0].startswith("#") and not lines[0].startswith("# name:"): del lines[0]
            lines.insert(0, f"# {themekit.tidy(typed, themekit.ABOUT_MAX) or name + ': a Needle Drop theme'}")
            with open(self.own(name), "w", encoding="utf-8") as h: h.write("\n".join(lines))
        except (OSError, UnicodeDecodeError): self.message = "Couldn't write the theme."; return
        self.edit = None; self.describing = ""; self.themes = themes(); self.note = f"Description of \"{name}\" saved."

    def picked(self, what):
        p = self.picker                               # its colors count at once, so that they're seen while picking
        self.values[p.key] = " ".join(p.colors) if p.colors != p.first else p.was
        if what is None: return
        self.picker = None
        if what == "cancel": self.values[p.key] = p.was
        elif what == "theme": self.values[p.key] = ""

    def start_edit(self, f):
        self.renaming = self.describing = ""
        t = self.shown(f[1]) if f[1] in LOOK and f[3] in ("num", "font") else self.values[f[1]]
        self.edit = [t, len(t)]; self.message = ""

    def limit(self):
        """The most characters the box being typed in takes."""
        if self.describing: return themekit.ABOUT_MAX
        return themekit.NAME_MAX if self.renaming or self.tool() else 120

    def finish_edit(self):
        if self.describing: return self.set_about(self.edit[0])
        if self.renaming: return self.rename_theme(self.edit[0])
        if self.tool(): return self.save_as(self.edit[0])
        f = self.field(); t = self.edit[0].strip()
        if f[3] in ("colors6", "colors2", "color"): t = re.sub(r"\s+", " ", t)
        if not t and f[1] in LOOK: self.values[f[1]] = ""; self.edit = None; return     # empty: the theme's again
        if not t: t = DEFAULTS[f[1]]
        if f[1] in LOOK and not self.values[f[1]] and t == self.shown(f[1]): self.edit = None; return      # (unchanged: still the theme's)
        if valid(f[1], t): self.values[f[1]] = t; self.edit = None; self.message = ""
        else:
            self.message = {"int": "That needs to be a whole number of pixels, such as 1008.",
                            "num": "That needs to be a number, such as 12 or 11.5.",
                            "opacity": "That needs to be a number from 0 to 1, such as 0.6.",
                            "opacity_opt": "That needs to be same, or a number from 0 to 1, such as 0.8.",
                            "color": "That needs to be a color written as # and six hex digits, such as #ff5ef1. Empty: the theme's.",
                            "colors6": "That needs six colors such as #5ef1ff, separated by spaces. Empty: the theme's.",
                            "colors2": "That needs two colors such as #bd5eff, separated by a space. Empty: the theme's.",
                            "font": "Type the name of a font, such as FiraCode Nerd Font.",
                            }[f[3]]

    def pick(self, n):
        opts = self.menu[0]; f = self.field()
        if opts[n][0].startswith(ACT): return self.act(opts[n][0])
        if f[3] == "sources":                     # adds or removes it; the list stays open
            name = opts[n][0]; on = self.values[f[1]].split()
            if name not in on: on.append(name)
            elif len(on) > 1: on.remove(name); remember_removed(name)
            else: self.message = "At least one source button has to stay."; return
            return self.chose(f, on, name)
        self.menu = None
        if opts[n][0] == "\0type": return self.start_edit(f)
        self.values[f[1]] = opts[n][0]

    def hold(self, n):
        """The mouse pressed on a source: held, to be dragged, or added or taken off when let go (drop)."""
        self.menu[1] = n; self.message = ""
        self.dragged, self.pressed, self.moved = self.menu[0][n][0], n, False

    def drag_source(self, x, y):
        """The held source, moved to where the mouse is among the buttons. True if the order changed."""
        if not (self.dragged and self.menu and self.field() and self.field()[3] == "sources"): return False
        over = next((w[1] for r, a, b, w in self.hits if w[0] == "pick" and r == y), None)
        if over is None or (over == self.pressed and not self.moved): return False
        self.moved = True                             # dragged, not clicked
        f = self.field(); on = self.values[f[1]].split(); new = self.dragged not in on
        if new: on.append(self.dragged)               # (one that was off: put among them)
        to = min(over, len(on) - 1)                   # (they're listed first, in order; below them: last)
        if on.index(self.dragged) == to and not new: return False
        on.remove(self.dragged); on.insert(to, self.dragged); self.chose(f, on, self.dragged)
        return True

    def drop(self):
        """The mouse let go: a source clicked, not dragged, is added or taken off."""
        name, self.dragged = self.dragged, ""
        if name and not self.moved and self.menu and self.field() and self.field()[3] == "sources": self.pick([o[0] for o in self.menu[0]].index(name))

    def chose(self, f, on, name):
        """The sources are now on: the open list again, still on name."""
        self.values[f[1]] = " ".join(on); self.message = ""
        opts = self.options(f)
        self.menu = [opts, next(n for n, o in enumerate(opts) if o[0] == name), self.menu[2]]

    def shift(self, d):
        """Moves the highlighted source's button earlier (-1) or later."""
        f = self.field(); name = self.menu[0][self.menu[1]][0]; on = self.values[f[1]].split()
        if name not in on: return
        a = on.index(name); b = a + d
        if 0 <= b < len(on): on[a], on[b] = on[b], on[a]; self.chose(f, on, name)

    def reset(self):
        """Every setting at its default (colors and font: the default theme's). Not saved yet."""
        self.values = {k: ("" if k in LOOK else v) for k, v in DEFAULTS.items()}
        self.message = ""; self.note = "Back to the defaults. Save to keep them."

    def quit(self):
        """The close button at the tab's top right (tabguard.py): like Cancel, from wherever you are."""
        if self.asking and self.asking[0] == QUIT: return self.ask_again()
        if self.picker: self.picked("cancel")
        self.menu = None; self.edit = None; self.renaming = self.describing = ""; self.message = self.note = ""
        if not self.changed(): return 0
        self.asking = (QUIT, 0); self.answer = "y"

    def button(self, act):
        if act == "cancel":
            if self.changed(): self.asking = ("Throw away your changes?", 0); self.answer = "y"
            else: return 0
        elif act == "reset":
            self.asking = ("Reset every setting to its default?", self.reset); self.answer = "y"
        elif act == "file":
            if self.changed(): self.asking = ("Throw away your changes, and edit the file instead?", 12); self.answer = "y"
            else: return 12
        else:
            write_config(config_text(self.values, self.look(), self.other))
            self.saved = dict(self.values); self.message = ""      # (stays here)
            applied = show_in_panel(self.saved, self.other)      # at once, all that can be without a restart
            if applied: self.previewed = None
            waiting = [f[2] for f in FIELDS if f[1] in RESTART and self.saved[f[1]] != self.started[f[1]]]
            if applied and not waiting: self.note = "Saved."; return None
            self.note = "Saved. Changes will be applied when the application is restarted."      # (shown if the answer is no)
            names = " and ".join(waiting) if len(" and ".join(waiting)) <= 24 else f"{len(waiting)} changes"
            self.asking = (f"Saved. Restart to apply {names}?" if applied else "Saved. Restart the panel now?", 10); self.answer = "y"

    def key(self, k):
        """Returns an exit code when the form is done."""
        if k == "quit": return self.quit()
        if k == "save-quit": return self.save_and_quit()
        if self.picker: return self.picked(self.picker.key_press(k))
        if self.asking:
            if k in ("left", "right", "tab", "shift-tab"): self.answer = "n" if self.answer == "y" else "y"; return None
            if k in ("enter", " "): k = self.answer
            if k in ("y", "Y", "n", "N", "esc"): self.answer = "n"      # (the next question starts on no)
            if k in ("y", "Y"):
                then = self.asking[1]
                if callable(then): self.asking = None; return then()
                return then
            if k in ("n", "N", "esc"):
                if self.asking[1] == 10: self.focus = len(self.items)      # (not restarting: back on Save)
                self.asking = None
            return None
        if self.menu:
            opts, hi, _ = self.menu
            self.message = ""
            acting = opts[0][0].startswith(ACT)
            if k == "delete" and self.field()[3] == "theme" and not acting: self.theme_actions(opts[hi][0])
            elif k in ("up", "shift-tab"): self.menu[1] = (hi - 1) % len(opts)      # (round: from an end to the other)
            elif k in ("down", "tab"): self.menu[1] = (hi + 1) % len(opts)
            elif k == "pgup": self.menu[1] = max(0, hi - 8)
            elif k == "pgdn": self.menu[1] = min(len(opts) - 1, hi + 8)
            elif k in ("enter", " ") and self.field()[3] == "sources":      # only adds (Del takes off; a click does either, drop)
                if opts[hi][0] not in self.values[self.field()[1]].split(): self.pick(hi)
            elif k == "enter": self.pick(hi)
            elif k in ("delete", "backspace") and self.field()[3] == "sources":      # takes its button off (never adds)
                if opts[hi][0] in self.values[self.field()[1]].split(): self.pick(hi)
            elif k in ("shift-up", "shift-down") and self.field()[3] == "sources": self.shift(-1 if k == "shift-up" else 1)
            elif k == "esc" and acting: self.themes_again(opts[0][0].split(":", 1)[1])
            elif k == "esc": self.menu = None; self.message = ""
            return None
        if self.edit is not None:
            t, cur = self.edit
            if k == "enter": self.finish_edit()
            elif k == "esc": self.edit = None; self.renaming = self.describing = ""; self.message = self.note = ""
            elif k == "backspace" and cur: self.edit = [t[:cur - 1] + t[cur:], cur - 1]
            elif k == "delete": self.edit = [t[:cur] + t[cur + 1:], cur]
            elif k == "left": self.edit[1] = max(0, cur - 1)
            elif k == "right": self.edit[1] = min(len(t), cur + 1)
            elif k == "home": self.edit[1] = 0
            elif k == "end": self.edit[1] = len(t)
            elif k == "ctrl-u": self.edit = ["", 0]
            elif len(k) == 1 and k.isprintable() and len(t) < self.limit(): self.edit = [t[:cur] + k + t[cur:], cur + 1]
            return None
        if k == "up": self.step(-1, True)
        elif k == "down": self.step(1, True)
        elif k in ("tab", "shift-tab"): self.other_tab(1 if k == "tab" else -1)
        elif k in ("left", "right") and self.focus >= len(self.items):      # round the buttons (up: back to the settings)
            n = len(self.items)
            self.focus = n + (self.focus - n + (-1 if k == "left" else 1)) % len(self.buttons); self.message = self.note = ""
        elif k in ("left", "right") and self.field() and self.field()[3] == "toggle": self.activate()
        elif k in ("left", "right") and self.field() and self.field()[3] in STEPPED: self.nudge(-1 if k == "left" else 1)
        elif k in ("enter", " "): return self.activate()
        elif k == "delete" and self.field() and self.field()[3] == "opacity_opt": self.values[self.field()[1]] = "same"
        elif k == "delete" and self.field() and self.field()[1] in LOOK: self.values[self.field()[1]] = ""      # the theme's again
        elif k == "esc":                              # from the settings to the buttons; from there, out
            if self.focus >= len(self.items): return self.button("cancel")
            self.back, self.focus = self.focus, len(self.items); self.message = self.note = ""
        elif k == "ctrl-s": return self.button("save")
        return None

    def click(self, x, y, button):
        """A click at column x, row y (from 0)."""
        if self.asking and not any(w[0] == "answer" and r == y and a <= x < b for r, a, b, w in self.hits):
            return self.ask_again()
        if self.picker:
            if self.picker.inside(x, y): return self.picked(self.picker.click(x, y))
            self.picked("use")                        # a click elsewhere keeps the color, and does what it's on
        if self.menu and self.in_menu(x, y) and not any(w[0] == "pick" and r == y and a <= x < b for r, a, b, w in self.hits):
            return None                               # on its edge or its bar: it stays open
        for row, a, b, what in self.hits:
            if row != y or not a <= x < b: continue
            if self.asking:
                if what[0] == "answer":
                    return self.key(what[1])                  # (as with the keyboard: the button stays lit)
                continue
            if what[0] == "pick":
                if self.field()[3] == "sources": return self.hold(what[1])
                self.pick(what[1]); return None
            if self.menu: break                       # outside the box: closes it
            if self.edit is not None: self.finish_edit()
            if self.edit is not None: return None     # (still something wrong with it)
            if what[0] == "button":                    # clicked: not held on to afterwards
                if self.focus < len(self.items): self.back = self.focus
                self.focus = len(self.items) + what[1]; code = self.button(self.buttons[what[1]][1])
                if code is not None or not self.asking: self.release()      # (a question: until it's answered)
                return code
            self.focus = what[1]; self.message = self.note = ""
            if what[0] == "step": return self.nudge(what[2])
            if what[0] == "set": self.values[FIELDS[self.items[what[1]][1]][1]] = what[2]; return None
            return self.activate()
        if self.menu: self.menu = None
        elif self.edit is not None: self.finish_edit()
        return None

    def in_menu(self, x, y):
        """On the open list or its bar of keys."""
        left, top, right, bottom = self.menu_box
        return left <= x < right and top <= y < bottom

    def ask_again(self):
        """The question gone for a moment and back, so it's seen to be waiting for its answer."""
        self.hidden = True; self.draw(); time.sleep(0.15); self.hidden = False
        return None

    def right_click(self, x, y):
        """Backs out of what's open, like Esc: closes the box (clicked outside it), stops typing. A question stays,
        and blinks: it takes an answer. On a color: the theme's. With nothing open it does nothing: leaving is Esc, or
        Cancel."""
        if not self.menu and self.edit is None and not self.asking and not self.picker:
            for row, a, b, what in self.hits:
                if row == y and a <= x < b and what[0] == "field" and FIELDS[self.items[what[1]][1]][1] in LOOK:
                    self.focus = what[1]; self.values[FIELDS[self.items[what[1]][1]][1]] = ""; return None
        if self.asking: return self.ask_again()
        if self.picker:                               # backing out of a box takes a click outside it
            return None if self.picker.inside(x, y) else self.picked("cancel")
        if self.menu:
            if self.field() and self.field()[3] == "theme" and not self.menu[0][0][0].startswith(ACT):
                for row, a, b, what in self.hits:      # on a theme in the list: rename or delete it
                    if what[0] == "pick" and row == y and a <= x < b: self.menu[1] = what[1]; self.theme_actions(self.menu[0][what[1]][0]); return None
            if not self.in_menu(x, y): self.menu = None; self.message = ""
            return None
        if self.edit is not None: return self.key("esc")
        self.release()
        return None                                   # (nothing open: it doesn't leave the settings)

    def scroll(self, d):
        self.hover = None                             # (what was under the mouse moves away: no underline until it moves)
        if self.picker: self.picked(self.picker.key_press("[" if d < 0 else "]"))
        elif self.menu: self.menu[1] = max(0, min(len(self.menu[0]) - 1, self.menu[1] + d))
        elif self.edit is None and not self.asking: self.step(d)      # (while typing, or asked: it stays on that setting)

KEYS = {"\x1b[A": "up", "\x1b[B": "down", "\x1b[C": "right", "\x1b[D": "left", "\x1b[H": "home", "\x1b[F": "end",
        "\x1b[1~": "home", "\x1b[4~": "end", "\x1b[3~": "delete", "\x1b[5~": "pgup", "\x1b[6~": "pgdn", "\x1b[Z": "shift-tab",
        "\x1b[999~": "quit", "\x1b[998~": "save-quit",      # (not keys: sent by tabguard.py)
        "\x1b[O": "blur", "\x1b[I": "focus", "\x1b[1;2A": "shift-up", "\x1b[1;2B": "shift-down",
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

def edit_file(form):
    """Opens the settings file in your text editor, then the form again as the file now is, where you were."""
    ensure()
    editor = os.environ.get("VISUAL") or os.environ.get("EDITOR") or next((e for e in ("nano", "micro", "vim", "vi") if shutil.which(e)), "")
    before, problems = read_settings(CONF)[0].get("theme"), ""
    try: subprocess.run(shlex.split(editor) + [CONF])
    except (OSError, ValueError, IndexError): problems = "Couldn't start a text editor: set EDITOR to one."
    new = Form()
    after = read_settings(CONF)[0].get("theme")
    if after != before:                               # chosen in the file just now: not what the panel still shows
        new.values["theme"] = new.saved["theme"] = after or DEFAULTS["theme"]
    new.back, new.top = form.back, form.top
    new.started = form.started
    new.focus = len(new.items) + [act for _, act in new.buttons].index("file")      # on Edit the file, however it was chosen
    if not problems:                                  # what music-viz would say about the file at its next start
        try: problems = subprocess.run(["bash", os.environ.get("MUSICVIZ_LAUNCHER") or shutil.which("music-viz") or os.path.join(HERE, "music-viz"),
                                        "--themes"], capture_output=True, text=True, timeout=10).stderr.strip()
        except (OSError, subprocess.TimeoutExpired): pass
    new.message = " ".join(problems.split())
    if not new.message: new.note = "Back from the file. Save to apply the changes in it."
    return new

def run():
    form = Form()
    fd = sys.stdin.fileno(); old = termios.tcgetattr(fd)
    signal.signal(signal.SIGWINCH, lambda *a: (sys.stdout.write("\x1b[2J"), form.draw()))
    signal.signal(signal.SIGHUP, lambda *a: sys.exit(0))      # (the tab closed: the panel goes back, below)
    code, dirty = None, True
    def screen(on):
        if on:
            sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[?1003h\x1b[?1004h\x1b[?1006h\x1b[2J")
            sys.stdout.write("\x1b]1337;SetUserVar=music_viz_form=MQ==\x07"); sys.stdout.flush(); tty.setraw(fd)      # (tabguard.py: it can be asked to quit)
        else:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
            form.flagged = False
            sys.stdout.write("\x1b]1337;SetUserVar=music_viz_unsaved\x07\x1b]1337;SetUserVar=music_viz_opacity\x07\x1b]1337;SetUserVar=music_viz_form\x07\x1b[?1003l\x1b[?1004l\x1b[?1006l\x1b[?25h\x1b[?1049l"); sys.stdout.flush()
    try:
        screen(True)
        while code is None:
            if dirty: form.draw(); form.retitle()
            dirty = False
            try:
                if form.sliding and not select.select([fd], [], [], 1 / 6)[0]: dirty = True; continue      # (what moves, on)
                data = os.read(fd, 4096).decode("utf-8", "replace")
            except InterruptedError: continue
            for e in events(data):
                if e[0] == "mouse" and e[1] == 35:           # moved, no button held: drawn again only if it matters
                    dirty = form.motion(e[2], e[3]) or dirty; continue
                if e == ("key", "blur"):                      # on another tab (another window: nothing changes)
                    if not looked_at(): form.sync_preview()
                    continue
                if e == ("key", "focus"): continue
                dirty = True
                if e[0] == "key": form.hover = None; code = form.key(e[1])      # (the keyboard: no underline until the mouse moves)
                elif not e[4]:
                    if form.picker: form.picker.held = None
                    form.drop()
                else:
                    b, x, y = e[1], e[2], e[3]
                    if b == 32:
                        if form.picker: form.picker.drag(x, y); form.picked(None)
                        else: dirty = form.drag_source(x, y) or dirty
                    elif b in (64, 65): form.scroll(-1 if b == 64 else 1)
                    elif b == 0: code = form.click(x, y, b)
                    elif b == 2: code = form.right_click(x, y)
                if code == 12:                                # edit the file, and back here
                    form.end_preview(); screen(False); form = edit_file(form); screen(True); code = None; break
                if code is not None: break
    finally:
        if code != 10: form.end_preview()
        form.retitle(TITLE)
        screen(False)
        if code == 11: sys.stdout.write("\x1b]1337;SetUserVar=music_viz_quit=MQ==\x07"); sys.stdout.flush(); time.sleep(0.5)      # saved: the panel closes
    return code

def ensure():
    """Writes a config with every setting at its default, if you have none yet."""
    if not os.path.exists(CONF):
        look = themes().get("default", ("", {}))[1]
        write_config(config_text({k: ("" if k in LOOK else v) for k, v in DEFAULTS.items()}, {**DEFAULTS, **look}))

def main(args):
    if args[:1] == ["--example"]:
        sys.stdout.write(config_text({k: ("" if k in LOOK else v) for k, v in DEFAULTS.items()}, DEFAULTS)); return 0
    if args[:1] == ["--ensure"]:
        ensure(); return 0
    if args: sys.exit(__doc__)
    return run()

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
