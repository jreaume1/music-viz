#!/usr/bin/env python3
"""The list of the panel's tabs (its "more" button, or Ctrl+Shift+M): the arrow keys or the mouse go through it,
Enter or a click goes to the tab, Esc leaves. A right click or Del on a tab: rename or delete it. Ctrl+click and
Shift+click select tabs (Shift: the first of a run, then its last; a click off them ends it all); dragged off the list, they (or just the one dragged) are dragged
as from the tab bar. It runs over the tab shown; tabguard.py does the going, changing and dragging. Run with: the id of
the tab shown, the player's tab id (it isn't deleted), then each tab's id and name. Or with --rename, a
tab's id and name: just the box for its new name."""
import base64, os, re, select, shutil, signal, sys, termios, time, tty

MOUSE = re.compile(r"\x1b\[<(\d+);(-?\d+);(-?\d+)([Mm])")
KEYS = re.compile(r"\x1b\[<\d+;-?\d+;-?\d+[Mm]|\x1b\[[0-9;]*[A-Za-z~]|\x1bO[A-Z]|.", re.S)
STEP = {"\x1b[A": -1, "\x1b[D": -1, "\x1bOA": -1, "\x1bOD": -1, "\x1b[Z": -1,      # up, left, Shift+Tab
        "\x1b[B": 1, "\x1b[C": 1, "\x1bOB": 1, "\x1bOC": 1, "\t": 1}              # down, right, Tab
DEL = "\x1b[3~"
SETTINGS = re.compile(r"music-viz settings( \d+)?|settings( \d+)? \(unsaved\)")      # (not renamed: the name says how it stands)
NAME_MAX = 40
WHITE = "48;2;238;238;238;38;2;16;16;16;1"                   # chosen: as selected tabs

def colors():
    """The theme's main and accent colors (music-viz writes them for the panel's scripts)."""
    found = {"MUSICVIZ_MAIN": "255;94;241", "MUSICVIZ_ACCENT": "94;241;255"}
    try:
        path = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "music-viz", "colors")
        with open(path, encoding="utf-8") as f:
            for line in f:
                k, _, v = line.strip().partition("=")
                if k in found and re.fullmatch(r"\d+;\d+;\d+", v): found[k] = v
    except (OSError, UnicodeDecodeError): pass
    return found["MUSICVIZ_MAIN"], found["MUSICVIZ_ACCENT"]

def say(what, value):
    """To tabguard.py."""
    sys.stdout.write(f"\x1b]1337;SetUserVar={what}={base64.b64encode(value.encode()).decode()}\x07"); sys.stdout.flush()

class Menu:
    def __init__(self, current, player, tabs):
        self.tabs, self.current, self.player, self.top = list(tabs), current, player, 0
        self.picked, self.held, self.anchor, self.ungrouped = [], None, None, False
        self.at = next((i for i, t in enumerate(tabs) if t[0] == current), 0)
        self.rows = {}      # screen row -> (index, first column, past the last)
        # a box over the list: what to do with a tab [(what, text)], a name being typed, or a question
        self.actions, self.chosen, self.name, self.asking, self.targets = None, 0, None, None, []
        self.box, self.hidden, self.answer = (0, 0, 0, 0), False, "y"
        self.spots = []     # (row, first column, past the last, what) in the box
        self.alone = False  # just the box to rename a tab: nothing under it, and gone with it

    # --- drawing
    def draw(self):
        cols, lines = shutil.get_terminal_size()
        main, accent = colors()
        gap = 1 if lines >= len(self.tabs) + 4 else 0      # room to breathe: under the heading, and over the keys
        room = max(1, lines - 2 - 2 * gap)
        self.top = max(0, min(max(self.top, self.at - room + 1), self.at, len(self.tabs) - room))
        wide = min(cols - 2, max(30, max(len(name) for _, name in self.tabs) + 8))
        left = (cols - wide) // 2
        high = min(room, len(self.tabs))
        first = max(0, (lines - high - 2 - 2 * gap) // 2)
        out = ["\x1b[?25l\x1b[2J", f"\x1b[{first + 1};1H\x1b[1;38;2;{main}m{'Go to tab'.center(cols).rstrip()}\x1b[0m"]
        self.rows, self.spots = {}, []
        if self.alone: out, high = ["\x1b[?25l\x1b[2J"], 0
        for n in range(high):
            i = self.top + n; ident, name = self.tabs[i]
            more = "▴" if n == 0 and self.top else "▾" if n == high - 1 and self.top + high < len(self.tabs) else " "
            mark = "›" if self.picked and i == self.at else "●" if ident == self.current else " "
            text = f" {mark} {name[:wide - 5]}".ljust(wide - 2) + f"{more} "
            white = ident in self.picked if self.picked else i == self.at      # (with none selected, the one chosen)
            look = WHITE if white else f"38;2;{accent}" + (";4" if i == self.at and self.picked else "")
            out.append(f"\x1b[{first + gap + n + 2};{left + 1}H\x1b[{look}m{text}\x1b[0m")
            self.rows[first + gap + n + 1] = (i, left, left + wide)
        hint = "Enter: go  Right click/Del: edit tab  Ctrl+click: pick  Shift+click: first, last  Esc: close"
        if self.actions: hint = "↑↓: choose  Enter: select  Esc: back"
        elif self.name is not None: hint = "Enter: rename  Esc: back"
        elif self.asking: hint = "y: yes  n: no"
        if self.alone: first, high = lines // 2, 1
        under = min(lines, first + high + 2 + 2 * gap)      # the keys' line
        if self.actions or self.name is not None or self.asking:
            box = self.boxed(cols, lines, main, accent)
            # no tabs showing from the box down: those lines cleared, and the keys under it
            out += [f"\x1b[{row + 1};1H\x1b[2K" for row in range(self.box[1], lines)] + box
            under = min(lines, max(under, self.box[3] + 1))
        out.append(f"\x1b[{under};1H\x1b[2m{hint[:cols].center(cols).rstrip()}\x1b[0m")
        sys.stdout.write("".join(out)); sys.stdout.flush()

    def boxed(self, cols, lines, main, accent):
        if self.actions: body = [(f" {text} ", n) for n, (_, text) in enumerate(self.actions)]
        elif self.name is not None: body = [(f" New name: {self.name}▏", None)]
        else: body = [(f" {self.asking} ", None), ("", None), ("   [ y: yes ]   [ n: no ]", "answers")]
        wide = min(cols - 2, max(30, max(len(t) for t, _ in body) + 1))
        high = len(body)
        x, y = (cols - wide - 2) // 2, max(0, (lines - high - 2) // 2)
        self.box = (x, y, x + wide + 2, y + high + 2)
        edge = f"\x1b[38;2;{accent}m"
        out = [f"\x1b[{y + 1};{x + 1}H{edge}┌{'─' * wide}┐\x1b[0m", f"\x1b[{y + high + 2};{x + 1}H{edge}└{'─' * wide}┘\x1b[0m"]
        for r, (text, what) in enumerate(body):
            row = y + r + 1
            inner = ("" if self.hidden else text)[:wide].ljust(wide)
            if self.actions:
                inner = f"\x1b[{WHITE}m{inner}\x1b[0m" if what == self.chosen else inner
                self.spots.append((row, x + 1, x + 1 + wide, what))
            elif what == "answers" and not self.hidden:
                for a, at in (("y", 3), ("n", 16)): self.spots.append((row, x + 1 + at, x + 1 + at + (10 if a == "y" else 9), a))
                part = lambda a, t: f"\x1b[{WHITE}m{t}\x1b[0m" if self.answer == a else t
                inner = "   " + part("y", "[ y: yes ]") + "   " + part("n", "[ n: no ]") + " " * (wide - 25)
            out.append(f"\x1b[{row + 1};{x + 1}H{edge}│\x1b[0m{inner}{edge}│\x1b[0m")
        return out

    # --- the box
    def edit(self, on):
        """What to do with the tab in row on (with it among selected ones: with them)."""
        ident, name = self.tabs[on]
        self.at, self.held = on, None
        if ident in self.picked and len(self.picked) > 1:
            self.targets = [i for i in self.picked if i != self.player]      # (the player stays)
            acts = [("delete", f"Delete {len(self.targets)} tabs" if len(self.targets) > 1 else f"Delete \"{dict(self.tabs)[self.targets[0]]}\"")]
        else:
            self.picked, self.anchor = [], None; self.targets = [ident]; acts = []
            if not SETTINGS.fullmatch(name): acts.append(("rename", f"Rename \"{name}\""))
            if ident != self.player: acts.append(("delete", f"Delete \"{name}\""))
        self.actions, self.chosen = acts + [("back", "Back")], 0

    def act(self, n):
        what = self.actions[n][0]; self.actions = None
        if what == "rename": self.name = next(name for i, name in self.tabs if i == self.targets[0])
        elif what == "delete":
            which = f"{len(self.targets)} tabs" if len(self.targets) > 1 else f"\"{next(name for i, name in self.tabs if i == self.targets[0])}\""
            self.asking, self.answer = f"Delete {which}?", "y"

    def close_box(self): self.actions = self.name = self.asking = None

    def rename(self):
        new, ident = self.name.strip(), self.targets[0]; self.name = None
        if not new: return None
        self.tabs = [(i, new if i == ident else name) for i, name in self.tabs]
        say("music_viz_edit", f"rename {ident} {new}")
        return None

    def delete(self):
        self.asking = None
        gone = [i for i in self.targets if i != self.player]
        say("music_viz_edit", " ".join(["delete", *gone]))
        leaving = self.current in gone or any(SETTINGS.fullmatch(name) for i, name in self.tabs if i in gone)      # (it asks, if unsaved)
        self.tabs = [t for t in self.tabs if t[0] not in gone]
        self.picked, self.anchor = [], None; self.at = max(0, min(self.at, len(self.tabs) - 1))
        return "" if leaving or not self.tabs else None

    def in_box(self, k):
        """A key or the mouse while a box is up."""
        if m := MOUSE.fullmatch(k):
            b, x, y, end = int(m[1]), int(m[2]) - 1, int(m[3]) - 1, m[4]
            on = next((what for row, a, z, what in self.spots if row == y and a <= x < z), None)
            inside = self.box[0] <= x < self.box[2] and self.box[1] <= y < self.box[3]
            if b & 32:
                if on is not None: 
                    if self.actions: self.chosen = on
                    elif self.asking: self.answer = on
                return None
            if end != "m" or b & 64: return None
            if self.asking:
                if b & 3 == 0 and on == "y": return self.delete()
                if b & 3 == 0 and on == "n": self.asking = None
                elif not inside:      # a question stays, and blinks: it takes an answer
                    self.hidden = True; self.draw(); time.sleep(0.15); self.hidden = False
            elif not inside: self.close_box()      # (backing out of a box takes a click outside it)
            elif self.actions and b & 3 == 0 and on is not None: self.act(on)
            return None
        if k in ("\x1b", "\x03"): self.close_box()
        elif self.actions:
            if k in STEP: self.chosen = (self.chosen + STEP[k]) % len(self.actions)
            elif k in ("\r", "\n", " "): self.act(self.chosen)
        elif self.name is not None:
            if k in ("\r", "\n"): return self.rename()
            if k in ("\x7f", "\x08"): self.name = self.name[:-1]
            elif k == "\x15": self.name = ""
            elif len(k) == 1 and k.isprintable() and len(self.name) < NAME_MAX: self.name += k
        else:
            if k in STEP: self.answer = "n" if self.answer == "y" else "y"; return None
            if k in ("\r", "\n", " "): k = self.answer
            if k in ("y", "Y"): return self.delete()
            if k in ("n", "N"): self.asking = None
        return None

    # --- the list
    def press(self, on, keys):
        ident = self.tabs[on][0]
        self.ungrouped = False
        if keys & 4:
            start = on if self.anchor is None else self.anchor      # (none marked: this is where it begins)
            span = range(start, on + (1 if on >= start else -1), 1 if on >= start else -1)      # from where it began
            self.picked = [self.tabs[i][0] for i in span]
            self.anchor = start
        elif keys & 16:
            was = ident in self.picked
            self.picked = [i for i in self.picked if i != ident] + ([] if was else [ident])
            self.anchor = None if was else on      # (one taken out: the next Shift+click begins anew)
        else:
            if self.picked and ident not in self.picked: self.picked, self.ungrouped = [], True      # a click off them
            self.anchor = None
        self.at, self.held = on, (on, keys)

    def reset(self):
        """Nothing selected, no run begun, the tab shown chosen: as the list opened."""
        self.picked, self.anchor = [], None
        self.at = next((i for i, t in enumerate(self.tabs) if t[0] == self.current), 0)

    def drag(self):
        on, keys = self.held; ident = self.tabs[on][0]; self.held = None
        chosen = self.picked if ident in self.picked else self.picked + [ident] if keys else [ident]
        return " ".join(["drag", ident, *chosen])

    def key(self, k):
        """None: stays open. Else the id of the tab to go to, "drag <the one held> <all>...", or "" for none."""
        if self.actions or self.name is not None or self.asking:
            done = self.in_box(k)
            return "" if self.alone and self.name is None else done
        count = len(self.tabs)
        if m := MOUSE.fullmatch(k):
            b, x, y, end = int(m[1]), int(m[2]) - 1, int(m[3]) - 1, m[4]
            on = self.rows.get(y)
            on = on[0] if on and on[1] <= x < on[2] else None
            button, keys = b & 3, b & 20                  # (4: Shift, 16: Ctrl)
            if b & 64: self.at = max(0, min(count - 1, self.at + (-1 if b & 1 == 0 else 1)))
            elif b & 32:
                if self.held and button == 0:
                    if on is None: return self.drag()      # off the list
                elif on is not None and button == 3: self.at = on
            elif end == "M":
                self.held = None
                if button == 0 and on is not None: self.press(on, keys)
            elif button == 2 and on is not None: self.edit(on)
            elif button in (0, 2):
                held, self.held = self.held, None
                if on is None:                            # a click outside the list: nothing selected, then closed
                    if held or keys: return None
                    if not self.picked: return "" if button == 0 else None
                    self.reset()
                elif held and held == (on, 0) and not keys and not self.ungrouped: return self.tabs[on][0]
            return None
        if k in STEP: self.at = (self.at + STEP[k]) % count
        elif k in ("\x1b[H", "\x1b[1~", "\x1bOH"): self.at = 0
        elif k in ("\x1b[F", "\x1b[4~", "\x1bOF"): self.at = count - 1
        elif k == DEL: self.edit(self.at)
        elif k in ("\r", "\n", " "): return self.tabs[self.at][0]
        elif k in ("\x1b", "\x03", "q"): return ""
        return None

def main(args):
    if args[:1] == ["--rename"] and len(args) == 3:
        menu = Menu("0", "0", [(args[1], args[2])]); menu.alone, menu.targets, menu.name = True, [args[1]], args[2]
    elif len(args) < 4: return 2
    else: menu = Menu(args[0], args[1], list(zip(args[2::2], args[3::2])))
    fd = sys.stdin.fileno(); old = termios.tcgetattr(fd)
    signal.signal(signal.SIGWINCH, lambda *a: menu.draw())
    chosen = None
    try:
        tty.setraw(fd); sys.stdout.write("\x1b[?1049h\x1b[?1003h\x1b[?1006h"); menu.draw()
        while chosen is None:
            try: data = os.read(fd, 1024).decode("utf-8", "replace")
            except InterruptedError: continue
            if not data: break
            for k in KEYS.findall(data):
                chosen = menu.key(k)
                if chosen is not None: break
            if chosen is None: menu.draw()
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sys.stdout.write("\x1b[?1003l\x1b[?1006l\x1b[?25h\x1b[?1049l")
        if chosen: say("music_viz_drag" if chosen.startswith("drag ") else "music_viz_goto", chosen)
        sys.stdout.flush()
        time.sleep(0.2)      # (what was said, read before the window is gone)
    return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
