"""Loaded into the panel's kitty (a watcher, see music-viz): a right click on a tab opens a menu to rename or delete it,
a middle click deletes it, and dragging moves it, out into a window of its own and back (several at once: Ctrl or
Shift+click selects them). The player's tab can be renamed, but not closed by a click or a key (the panel's close
button still closes the panel). The other tabs have a row at their top (topbar.py) with a terminal button and one that closes just that tab.
While the panel is pinned, maximized or fullscreen, no new kitty window is made."""
import os
import re
import signal
import subprocess
import sys
import time

from kitty import tabs as tabs_module
from kitty.boss import Boss
from kitty.fast_data_types import (GLFW_MOD_CONTROL, GLFW_MOD_SHIFT, GLFW_MOD_SUPER, GLFW_MOUSE_BUTTON_LEFT, GLFW_MOUSE_BUTTON_MIDDLE, GLFW_MOUSE_BUTTON_RIGHT, GLFW_PRESS, GLFW_RELEASE, NO_CLOSE_REQUESTED, WINDOW_FULLSCREEN, toggle_fullscreen,
                                  WINDOW_MAXIMIZED, add_timer, focus_os_window, get_boss, get_os_window_geometry,
                                  get_tab_being_dragged, pt_to_px, set_application_quit_request, set_tab_being_dragged)
from kitty.rgb import color_as_int, color_from_int
from kitty.tab_bar import TabBar
from kitty.tabs import Tab, TabManager
from kitty.window import Window

CLOSE = 4                                                    # the close button: this many cells in from the right
SETTINGS = ("music-viz settings", "settings (unsaved)")      # its name says how it stands (settings.py): not renamed
SETTINGS_NAME = re.compile(r"music-viz settings(?: (\d+))?|settings(?: (\d+))? \(unsaved\)")      # (a second one: numbered)
PLAYER_NAME = re.compile(r"Needle Drop player( \d+)?")
open_menus = set()                                           # tabs with a menu or the rename box up

def kept(tab):      # the player's, whatever it's called now: it has the window session.conf names nowplaying
    return tab is not None and any(w.override_title == "nowplaying" for w in tab)

def player(tab):    # that one, or one made in another window (closed and moved like any tab)
    return tab is not None and any(w.override_title in ("nowplaying", "nowplaying2") for w in tab)

def settings_tab(tab):
    return tab is not None and (SETTINGS_NAME.fullmatch(tab.name or '') or any(w.user_vars.get("music_viz_form") for w in tab))

ONE_EACH = (player, settings_tab)      # a window has no more than one tab of each

def clashes(tab, manager):
    return any(is_(tab) and any(is_(t) for t in manager if t is not tab) for is_ in ONE_EACH)

HERE = os.path.dirname(os.path.abspath(__file__))

def make_player(window):
    """This window's Needle Drop player, shown. It has no more than one: none yet, one is made, as the panel's, in a new
    tab."""
    boss, tab = get_boss(), window.tabref()
    if tab is None or (manager := tab.tab_manager_ref()) is None: return
    if found := next((t for t in manager if player(t)), None): return manager.set_active_tab(found) and None
    extra = f"{window.id}-{int(time.time())}"
    own = f"--env=MUSICVIZ_EXTRA={extra}"      # its own folder and socket (nowplaying.sh, visualizer.py)
    # numbered from 2: the one without a number is the panel's own, which closes everything
    taken = {t.name for m in boss.all_tab_managers for t in m}
    name = next(n for i in range(2, 99) if (n := f"Needle Drop player {i}") not in taken)
    top = boss.call_remote_control(window, ("launch", "--type=tab", f"--match=window_id:{window.id}", "--tab-title", name,
                                            "--title", "nowplaying2", f"--var={EXTRA}={extra}", own, os.path.join(HERE, "nowplaying.sh")))
    if not top: return
    boss.call_remote_control(window, ("goto-layout", f"--match=window_id:{top}", "splits"))
    boss.call_remote_control(window, ("launch", f"--match=window_id:{top}", f"--next-to=id:{top}", "--location=hsplit", "--bias=59", "--keep-focus",
                                      "--title", "cava2", own, os.path.join(HERE, "cava-loop.sh")))

EXTRA = "music_viz_extra"                                    # marks another player's window with its folder's name

def pop_state(tab):
    """What the pop button of a player that isn't the panel's does: "back" into the panel (its window has none), "out"
    into a window of its own (it shares this one), "" nothing."""
    if tab is None or (manager := tab.tab_manager_ref()) is None: return ""
    main = get_boss().os_window_map.get(main_window())
    if pulled_out(tab.os_window_id) and main is not None and not any(player(t) for t in main): return "back"
    return "out" if len(manager.tabs) > 1 else ""

def pop_player(window):
    """That button (musicviz-url.sh). True: nothing to do."""
    tab = window.tabref() if window is not None else None
    what = pop_state(tab) if player(tab) and not kept(tab) else ""
    if not what: return True
    add_timer(lambda *a: put_back(tab) if what == "back" else get_boss()._move_tab_to(tab), 0, False)

def tell(run, name, value):
    """A word to a player (nowplaying.sh), in its folder: news is drawn at once."""
    try:
        try:
            with open(os.path.join(run, name), encoding="utf-8") as f: was = f.read()
        except FileNotFoundError: was = None
        if was == value: return
        with open(os.path.join(run, name), "w", encoding="utf-8") as f: f.write(value)
        with open(os.path.join(run, "pid"), encoding="utf-8") as f: os.kill(int(f.read()), signal.SIGUSR1)
    except (OSError, ValueError): pass      # (not there yet)

def pop_buttons():
    """Each player is told whether its window fills the screen, and the ones that aren't the panel's what their pop
    button does."""
    def look(*args):
        for manager in get_boss().all_tab_managers:
            for tab in manager:
                for w in tab:
                    if w.override_title == "nowplaying": run = run_dir()
                    elif extra := w.user_vars.get(EXTRA): run = f"{run_dir()}-extra-{extra}"; tell(run, "popbtn", pop_state(tab))
                    else: continue
                    tell(run, "fs", "1" if screenful(tab.os_window_id) else "")

    add_timer(look, 0.4, True)

# The fullscreen button. A pinned panel is held to its size: pin.py lets go of it and fills the screen in one step.
# Left by the same button, it's popped out; by the pin button, pinned again.
from_pinned = {}             # os window id of a panel that went from pinned -> filled the screen yet, or looks until then
working = []                 # the pin.py at work

def screenful(os_window_id):
    shape = get_os_window_geometry(os_window_id)
    return bool(shape) and shape.get("state") == WINDOW_FULLSCREEN

def is_popped():
    return os.path.exists(os.path.join(run_dir(), "popped"))

def pin_run(what):
    working[:] = [subprocess.Popen(["python3", "-I", os.path.join(HERE, "pin.py"), what], stdin=subprocess.DEVNULL)]

def toggle_full(window):
    """The window filling the screen, or out of that."""
    tab = window.tabref() if window is not None else None
    if tab is None or working and working[0].poll() is None: return
    where, mac = tab.os_window_id, sys.platform == "darwin"
    if screenful(where):
        if from_pinned.pop(where, None) is not None: pin_run("unfull")
        else: toggle_fullscreen(where)
    elif os.environ.get("MUSICVIZ_POP") and where == main_window() and pinned() and not is_popped():
        if not mac: from_pinned[where] = 0      # (a Mac's goes back to its popped out place by itself)
        pin_run("full")
    else: toggle_fullscreen(where)

def pin_from_full(window):
    """The pin button while the panel fills the screen. True: it doesn't."""
    tab = window.tabref() if window is not None else None
    if tab is None or sys.platform == "darwin": return True      # (mac/pin.py leaves fullscreen itself)
    where = tab.os_window_id
    if not (where == main_window() and screenful(where) and pinned() and is_popped()): return True
    from_pinned.pop(where, None); pin_run("pinback")

def left_full():
    """Fullscreen left some other way (Plasma's own keys): popped out, as the button leaves it."""
    def look(*args):
        for where, state in list(from_pinned.items()):
            if screenful(where): from_pinned[where] = True
            elif state is True or state >= 15 or where not in get_boss().os_window_map:
                del from_pinned[where]
                if state is True and where in get_boss().os_window_map and is_popped(): pin_run("unfull")
            else: from_pinned[where] = state + 1

    add_timer(look, 0.3, True)

def open_settings(window):
    """This window's settings tab, shown. It has no more than one: none yet, one is made."""
    boss, tab = get_boss(), window.tabref()
    if tab is None or (manager := tab.tab_manager_ref()) is None: return
    if found := next((t for t in manager if settings_tab(t)), None): return manager.set_active_tab(found) and None      # (True would say nothing was done)
    # the first without a number, then 2 and so on, the lowest free
    taken = {int(m[1] or m[2] or 1) for q in boss.all_tab_managers for t in q if (m := SETTINGS_NAME.fullmatch(t.name or ""))}
    i = next(i for i in range(1, 99) if i not in taken)
    number = f" {i}" if i > 1 else ""
    boss.call_remote_control(window, ("launch", "--type=tab", f"--match=window_id:{window.id}", "--tab-title", SETTINGS[0] + number,
                                      f"--env=MUSICVIZ_SETTINGS_NUMBER={number}",
                                      os.path.join(HERE, "settings.sh"), "--in-tab"))

def ask_name(tab, over):
    """A box for the tab's new name (tabmenu.py), over window over. Empty, Esc, a click outside it, or going to another
    tab (drop_prompts): as it was."""
    boss, shown = get_boss(), over and over.tabref()
    if shown is None or any(w.user_vars.get(LISTING) for w in shown): return
    over = max((w for w in shown if not w.user_vars.get(DOCK)), key=lambda w: w.geometry.bottom - w.geometry.top, default=over)
    boss.call_remote_control(over, ("launch", "--type=overlay", f"--match=window_id:{over.id}", f"--var={LISTING}=1",
                                    "python3", "-I", TABMENU, "--rename", str(tab.id), (tab.name or tab.title).strip()))

def drop_prompts(manager):
    """Gone to another tab: a rename box or the list of tabs left behind is closed, nothing changed."""
    for tab in manager:
        if tab is not manager.active_tab:
            for w in tab:
                if w.user_vars.get(LISTING): get_boss().mark_window_for_close(w)

def menu(tab):
    """For this tab, over the one that's shown: rename it, delete it, or leave it be."""
    boss, key = get_boss(), tab.id
    if key in open_menus: return
    name = (tab.name or tab.title).strip()
    over = lambda: getattr(tab.tab_manager_ref(), "active_window", None) or boss.active_window      # (in the window whose bar was clicked)
    found = lambda: next((t for m in boss.all_tab_managers for t in m if t.id == key), None)

    def chosen(answer):
        open_menus.discard(key)
        if (t := found()) is None: return
        if answer == "r":
            add_timer(lambda *a: ask_name(t, over()), 0.05, False)      # (once this box is gone)
        elif answer == "d" and not kept(t): boss.close_tab_no_confirm(t)

    choices = ([] if SETTINGS_NAME.fullmatch(name) else ["r;green:Rename"]) + ([] if kept(tab) else ["d;red:Delete"]) + ["c;yellow:Cancel"]
    open_menus.add(key)
    boss.choose(f"Tab: {name}", chosen, *choices, window=over(), default="c", title="Tab")

def filling(os_window_id):
    """Full screen or maximized."""
    shape = get_os_window_geometry(os_window_id)
    return bool(shape) and shape.get("state") in (WINDOW_FULLSCREEN, WINDOW_MAXIMIZED)

def pinned():
    """Held in its place: by KWin's rule for the panel's window class (which a new window of it would get too), or as a
    pinned panel on a Mac."""
    if os.environ.get("MUSICVIZ_PINNED") == "1": return True
    try:
        rules = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "kwinrulesrc")
        with open(rules, encoding="utf-8") as f: return "wmclass=pinned-music" in f.read().splitlines()
    except (OSError, UnicodeDecodeError): return False

def fixed(os_window_id):
    """Pinned, maximized or fullscreen."""
    return pinned() or bool(os_window_id) and filling(os_window_id)

LOOK_AGAIN = []                                              # see_through()'s, to run at once
DOCK = "music_viz_top"                                       # marks the one row window with the buttons (topbar.py)
TOPBAR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "topbar.py")

def tend(tab_id):
    """The other tabs get the player's pop out, terminal and close buttons: a window of one row docked to their top
    (topbar.py), where the panel can pop out (as the player's button for it)."""
    boss = get_boss()
    tab = boss.tab_for_id(tab_id)
    if tab is None: return
    docks = [w for w in tab if w.user_vars.get(DOCK)]
    own = [w for w in tab if not w.user_vars.get(DOCK)]
    loose = pulled_out(tab.os_window_id)                     # in a window of its own: its row can put it back
    kind = "loose" if loose else "panel"
    want = bool(own) and not player(tab) and (loose or bool(os.environ.get("MUSICVIZ_POP")))
    kind += " player"                                        # to this window's player (make_player)
    if not settings_tab(tab): kind += " gear"      # to the settings (open_settings)
    if screenful(tab.os_window_id): kind += " big"      # the fullscreen button leaves it
    if docks and docks[0].user_vars.get(DOCK) != kind: want = False      # (moved: made again for where it is now)
    if want and not docks:
        boss.call_remote_control(own[0], ("launch", "--type=tab-dock", "--dock-edge=top", "--dock-size=1", "--dock-skip-focus", "--keep-focus",
                                          f"--match=window_id:{own[0].id}", f"--var={DOCK}={kind}", "--spacing=padding-bottom=0", "python3", "-I", TOPBAR, *kind.split()))
    elif docks and not want: boss.mark_window_for_close(docks[0])
    elif docks: level(tab, docks[0])

def level(tab, dock):
    """Its row at the height of the player's first: kitty centers each tab's leftover pixels on its own."""
    first = next((t for m in get_boss().all_tab_managers for t in m if t.os_window_id == tab.os_window_id and player(t)), None)
    tops = [w.geometry.top for w in first or () if w.geometry.bottom > w.geometry.top]
    if not tops or dock.geometry.bottom <= dock.geometry.top: return
    top = min(tops)
    if abs(top - dock.geometry.top) <= 1 or getattr(dock, "music_viz_level", None) == top: return      # (tried once for it)
    dock.music_viz_level = top
    per_point = pt_to_px(1000, tab.os_window_id) / 1000
    padding = max(0, dock.effective_padding("top") + top - dock.geometry.top)
    dock.patch_edge_width("padding", "top", padding / per_point)
    tab.relayout()

def buttons():
    """tend() after each change of a tab's layout, and when it's shown (popped out or put back since)."""
    relayout, switch = Tab.relayout, TabManager.set_active_tab_idx
    due = set()

    def later(tab_id):      # (not in the middle of what's changing)
        if tab_id in due: return
        due.add(tab_id)
        add_timer(lambda *a: (due.discard(tab_id), tend(tab_id)), 0, False)

    def relaid(self):
        relayout(self); later(self.id)

    def switched(self, idx):
        done = switch(self, idx)
        if self.active_tab is not None: later(self.active_tab.id); add_timer(lambda *a: drop_prompts(self), 0, False)
        return done

    Tab.relayout, TabManager.set_active_tab_idx = relaid, switched

def pressed(window, value):
    """A button of that row was clicked."""
    boss, tab = get_boss(), window.tabref()
    if tab is None or not window.user_vars.get(DOCK): return
    what = value.split()[0] if value.split() else ""
    if what == "term":
        boss.call_remote_control(window, ("launch", "--type=tab", f"--match=window_id:{window.id}", "--tab-title", "terminal",      # in this window
                                          f"--cwd={os.path.expanduser('~')}"))
    elif what == "back": put_back(tab)
    elif what == "player": make_player(window)
    elif what == "gear": open_settings(window)
    elif what == "full": toggle_full(window)
    elif what == "close":      # that tab alone (the player's close button closes the panel)
        form = next((w for w in tab if w.user_vars.get("music_viz_form")), None)
        if form is not None: form.write_to_child(b"\x1b[999~"); boss.set_active_window(form)      # the settings screen asks first, if unsaved
        else: boss.close_tab_no_confirm(tab)

def back_home(window):
    """The pop button of the player, pulled out on its own: into the panel again. True: it isn't, so the button does
    its usual."""
    if pin_from_full(window) is None: return
    tab = window.tabref() if window is not None else None
    if not kept(tab) or not pulled_out(tab.os_window_id): return True
    add_timer(lambda *a: put_back(tab), 0, False)

def put_back(tab):
    """A pulled out tab into the panel again, where it was among the tabs, and shown."""
    boss, main = get_boss(), main_window()
    if not main or tab.os_window_id == main: return
    at = getattr(tab, "music_viz_home", None)
    moved = boss._move_tab_to(tab, main)
    manager = boss.os_window_map.get(main)
    if moved is None and kept(tab) and manager is not None and any(player(t) for t in manager):
        boss.choose("The panel has a Needle Drop player already: close that one first.", lambda answer: None, "o;green:OK", window=tab.active_window, title="Needle Drop")
    if moved is None or manager is None: return
    if at is not None:
        here = manager.tabs.index(moved); to = max(0, min(at, len(manager.tabs) - 1)); step = 1 if here < to else -1
        for i in range(here, to, step): manager.swap_tabs(i, i + step)
    manager.set_active_tab(moved); manager.mark_tab_bar_dirty()
    focus_os_window(main, True)

def run_dir():
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "music-viz-panel")

def unsaved():
    """The settings screens with changes not saved (settings.py says so)."""
    return [w for w in get_boss().window_id_map.values() if w.user_vars.get("music_viz_unsaved")]

def close_panel():
    os.kill(os.getpid(), signal.SIGTERM)

asking = set()      # not empty: the question below is up

def others():
    """There's more than the player to close with it: other tabs, here or in other windows."""
    return sum(len(m.tabs) for m in list(get_boss().all_tab_managers)) > 1

def ask_to_close():
    """The app is to close, with settings not saved or other tabs or windows that go with it: asked. Unsaved: save them first,
    throw them away, or stay."""
    boss = get_boss()
    # asked where the panel's own player is
    main = next((m.os_window_id for m in list(boss.all_tab_managers) if any(kept(t) for t in m)), 0) or main_window()
    manager = boss.os_window_map.get(main)
    if manager is None: return close_panel()
    focus_os_window(main, True)
    if asking: return
    player = next((t for t in manager if kept(t)), None)
    if player is not None: manager.set_active_tab(player)

    def chosen(answer):
        asking.clear()
        if answer in ("q", "a"): close_panel()
        elif answer == "s":
            forms = unsaved()
            if not forms: return close_panel()
            tab = forms[0].tabref()      # shown, should something in it need putting right first
            if tab is not None and (there := tab.tab_manager_ref()) is not None: there.set_active_tab(tab); tab.set_active_window(forms[0])
            forms[0].write_to_child(b"\x1b[998~")

    asking.add(True)
    what = "every music-viz window" if len(boss.os_window_map) > 1 else "all the other tabs too"
    every = f"Closing the first Needle Drop player closes {what}." if others() else ""
    if unsaved():
        text, choices = f"{every} Your settings have unsaved changes.".strip(), ("s;green:Save and quit", "q;red:Quit without saving", "c;yellow:Cancel")
    else: text, choices = every or "Close music-viz?", ("a;red:Close all", "c;yellow:Cancel")
    boss.choose(text, chosen, *choices, window=manager.active_window, default="c", title="Close music-viz")

def close_requests():
    """The panel's close button leaves a note (musicviz-url.sh): asked first, where there's reason to."""
    note = os.path.join(run_dir(), "close-asked")

    def look(*args):
        try: os.remove(note)
        except OSError: return
        if unsaved() or others(): ask_to_close()
        else: close_panel()

    try: os.remove(note)      # (left from before)
    except OSError: pass
    add_timer(look, 0.2, True)

def asked_first():
    """The player's window closed by its title bar, or kitty told to quit: asked about unsaved settings first."""
    confirm, leave = Boss.confirm_os_window_close, Boss.quit

    def closing(self, os_window_id):
        ends = any(kept(t) for t in self.os_window_map.get(os_window_id) or ())      # the app with it
        if not (ends and others() or unsaved() and (ends or os_window_id == main_window())): return confirm(self, os_window_id)
        self.mark_os_window_for_close(os_window_id, NO_CLOSE_REQUESTED)
        ask_to_close()

    def quitting(self, *args):
        if not unsaved(): return leave(self, *args)
        set_application_quit_request(NO_CLOSE_REQUESTED)
        ask_to_close()

    Boss.confirm_os_window_close, Boss.quit = closing, quitting

def on_set_user_var(boss, window, data):
    if data.get("key") == "music_viz_edit" and (asked := data.get("value")):
        change(window, asked.decode("utf-8", "replace") if isinstance(asked, bytes) else asked)
    if data.get("key") == "music_viz_drag" and (asked := data.get("value")):
        drag_from(window, asked.decode("utf-8", "replace") if isinstance(asked, bytes) else asked)
    if data.get("key") == "music_viz_goto" and (found := data.get("value")):
        go_to(window, found.decode("utf-8", "replace") if isinstance(found, bytes) else found)
    if data.get("key") == "music_viz_unsaved":
        flag = os.path.join(run_dir(), "unsaved")
        try:
            if unsaved(): os.makedirs(run_dir(), 0o700, exist_ok=True); open(flag, "w").close()
            else: os.remove(flag)
        except OSError: pass
    if data.get("key") == "music_viz_quit" and data.get("value"):      # saved: closed, once every window's settings are
        def quit_(*a):
            if left := [w for w in unsaved() if w is not window]: left[0].write_to_child(b"\x1b[998~")
            else: close_panel()
        add_timer(quit_, 0.1, False)
    if data.get("key") == "music_viz_opacity" and LOOK_AGAIN: add_timer(LOOK_AGAIN[0], 0, False)
    if data.get("key") == "music_viz_press" and data.get("value"):
        value = data["value"]
        pressed(window, value.decode("utf-8", "replace") if isinstance(value, bytes) else value)

def see_through():
    """Each window's background opacity, as set for what it is now. Changed only when that, or a setting, changes: what
    you set with kitty's own keys (Ctrl+Shift+A, then M or L) stays until then."""
    last, read = {}, [None, {}]

    def settings():
        path = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "music-viz", "colors")
        try:
            stamp = os.stat(path).st_mtime_ns
            if stamp != read[0]:
                with open(path, encoding="utf-8") as f: read[:] = stamp, dict(l.strip().split("=", 1) for l in f if "=" in l)
        except (OSError, UnicodeDecodeError): pass
        return read

    def look(*args):
        boss, (stamp, set_) = get_boss(), settings()
        base = set_.get("MUSICVIZ_OPACITY")
        if base is None: return
        popped = os.path.exists(os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "music-viz-panel", "popped"))
        for manager in boss.all_tab_managers:
            window, tab = manager.os_window_id, manager.active_tab
            loose = pulled_out(window)
            wanted = (("FULL", filling(window)),
                      ("TABS", not loose and tab is not None and not player(tab)), ("POPPED", loose or popped),
                      ("PINNED", not loose and not popped and pinned()))
            value = next((v for name, on in wanted if on and (v := set_.get(f"MUSICVIZ_OPACITY_{name}", "same")) != "same"), base)
            value = next((v for w in tab or () if (v := w.user_vars.get("music_viz_opacity"))), value)      # (being chosen: settings.py)
            if last.get(window) == (value, stamp): continue
            try: boss._set_os_window_background_opacity(window, float(value))
            except ValueError: continue
            last[window] = (value, stamp)

    add_timer(look, 0.4, True)
    LOOK_AGAIN.append(look)

def numbered():
    """New terminals: "terminal", then "terminal 2" and so on, the lowest one free (they're all asked for as "terminal")."""
    named = Tab.set_title

    def set_title(self, title):
        if title == "terminal":
            taken = {t.name for m in get_boss().all_tab_managers for t in m if t.id != self.id}
            n = 2
            while title in taken: title, n = f"terminal {n}", n + 1
        return named(self, title)

    Tab.set_title = set_title

LOOSE = "needle-drop-tab"      # the window class of a tab pulled out: not the panel's, whose pin rule would lay it over the panel

MAIN = [0]                   # the panel's window, once found

def main_window():
    """The panel's OS window: the one the player started in, wherever that goes (0: none)."""
    managers = list(get_boss().all_tab_managers)
    if not any(m.os_window_id == MAIN[0] for m in managers):
        MAIN[0] = next((m.os_window_id for m in managers if any(kept(t) for t in m)), 0)
    return MAIN[0]

def pulled_out(os_window_id):
    main = main_window()
    return bool(main) and os_window_id != main

def pop_panel():
    """The whole panel popped out, as by the player's button: where it's pinned, and isn't out already."""
    if os.environ.get("MUSICVIZ_POP") and pinned() and not os.path.exists(os.path.join(run_dir(), "popped")):
        subprocess.Popen(["python3", "-I", os.path.join(HERE, "pin.py"), "toggle"], stdin=subprocess.DEVNULL)

def draggable():
    """Tabs are moved by kitty's own drag and drop: along the bar, out into a window of their own, and back. A window
    pulled out always has its tab bar, to drag the tab back by."""
    move, visible = Boss._move_tab_to, TabManager.tab_bar_should_be_visible.fget
    over, start = Boss.on_drop_move, TabManager.start_tab_drag
    inside = set()      # not empty: the tab being dragged is over the window it's from

    def hovering(self, os_window_id, x, y, from_self, is_leave):
        tab_id, started = get_tab_being_dragged()[:2]
        if from_self and started and (tab := self.tab_for_id(tab_id)) is not None:
            inside.clear()
            if os_window_id == tab.os_window_id and not is_leave: inside.add(tab_id)
        return over(self, os_window_id, x, y, from_self, is_leave)

    def carried(self, pixels, width, height):
        """What follows the mouse: the tab as it is in the bar, its rectangle and name (not a picture of its window too)."""
        held = get_tab_being_dragged()[0]
        group = together(self.tab_for_id(held))
        if not group and picked: mark([])      # another one is dragged: alone
        more = f" +{len(group) - 1}" if group else ""
        cells = next((e.x.end - e.x.start for e in self.tab_bar.tab_extents if e.tab_id == held), 24)
        wide = max(1, cells) * self.tab_bar.cell_width
        draw, send = tabs_module.draw_single_line_of_text, tabs_module.start_drag_with_data
        tabs_module.draw_single_line_of_text = lambda window, title, fg, bg, _: draw(window, (title.strip()[:max(1, cells - 1 - len(more))] + more).center(cells - 1), fg, bg, wide)
        tabs_module.start_drag_with_data = lambda window, data, pictures: send(window, data, (pictures[0], pictures[0]))
        inside.clear()
        try: return start(self, pixels, width, height)
        finally: tabs_module.draw_single_line_of_text, tabs_module.start_drag_with_data = draw, send

    # never into another tab's contents (as a split of it), and resting on a tab while dragging doesn't open it
    Boss.on_drop_move, TabManager.start_tab_drag = hovering, carried
    Boss._tab_merge_target = lambda self, *args: None
    TabManager._update_drag_hover = lambda self, *args, **kwargs: self._cancel_drag_hover()

    carrying = []      # the tabs moved together just now, the leading one first among equals: (all of them, it)

    def moved(self, tab=None, target_os_window_id=None):
        tab = tab or self.active_tab
        group = together(tab)
        if not group: return one(self, tab, target_os_window_id)
        there = self.os_window_map.get(target_os_window_id) if target_os_window_id is not None else None
        if there is not None and tab.os_window_id != target_os_window_id and any(clashes(t, there) for t in group): return None      # all or none
        # all of the panel's tabs at once: that's the panel popping out, as it is
        if target_os_window_id is None and tab.os_window_id == main_window() and len(group) == len(self.os_window_map[tab.os_window_id].tabs):
            if tab.id in inside: inside.clear(); return None      # (let go over its own window)
            mark([])
            return pop_panel()
        head = next((t for i in (begun[0], *picked) for t in group if t.id == i), tab)
        mark([])      # (moved tabs are new ones to kitty)
        done = one(self, tab, target_os_window_id)
        if done is None: mark(group); return None
        there = [done if t is tab else one(self, t, done.os_window_id) for t in group]
        there = [t for t in there if t is not None]
        manager = self.os_window_map[done.os_window_id]
        side_by_side(manager, there, done)
        # moved out or back: no longer selected. Popped out, the first one chosen is the one open
        manager.set_active_tab(next((new for old, new in zip(group, there) if old is head), done) if target_os_window_id is None else done)
        carrying[:] = [(there, done)]
        return done

    drop = TabManager.on_tab_drop

    def dropped(self, *args, **kwargs):
        held = self.tab_being_dropped
        group = together(get_boss().tab_for_id(held.tab_id)) if held is not None else []
        lead = next((t for t in group if t.id == held.tab_id), None) if group else None
        coming = get_boss().tab_for_id(held.tab_id) if held is not None else None
        was = self.active_tab if coming is not None and coming.os_window_id != self.os_window_id else None      # (from another window)
        carrying.clear()
        done = drop(self, *args, **kwargs)
        if carrying: side_by_side(self, *carrying.pop())      # (from another window, and kitty has put the one in place)
        elif lead is not None and lead in self.tabs: side_by_side(self, group, lead)      # along its own bar
        if was is not None and was in self.tabs: self.set_active_tab(was)      # what was open here stays open
        elif coming is not None and coming in self.tabs: self.tab_bar.music_viz_reveal = coming.id; self.mark_tab_bar_dirty()
        return done

    TabManager.on_tab_drop = dropped

    def one(self, tab, target_os_window_id):
        main = main_window()      # (found before anything moves)
        # the player's goes out too, but not leaving the panel empty
        if tab is not None and kept(tab) and target_os_window_id is None and tab.os_window_id == main and len(self.os_window_map[main].tabs) < 2: return None
        there = self.os_window_map.get(target_os_window_id) if target_os_window_id is not None else None
        if tab is not None and there is not None and tab.os_window_id != target_os_window_id and clashes(tab, there): return None      # has one already
        source = tab.os_window_id if tab is not None else 0
        home = getattr(tab, "music_viz_home", None)
        if tab is not None and tab.os_window_id == main: home = self.os_window_map[tab.os_window_id].tabs.index(tab)
        if tab is not None and target_os_window_id is None:
            if tab.id in inside: inside.clear(); return None      # let go over its own window: it stays
            manager = self.os_window_map[self.add_os_window(wclass=LOOSE, wname=LOOSE)]
            manager.created_in_session_name = tab.created_in_session_name
            target_os_window_id = manager.os_window_id
        done = move(self, tab, target_os_window_id)
        if done is not None: done.music_viz_home = home      # (for its back button)
        # tabs taken away from a window with a player: the player is what it shows
        if done is not None and done.os_window_id != source and (left := self.os_window_map.get(source)) is not None:
            if stays := next((t for t in left if player(t)), None): left.set_active_tab(stays)
        return done

    Boss._move_tab_to = moved
    closed = Boss.on_os_window_closed

    def gone(self, os_window_id, *args):      # the player's window closed (its title bar, popped out): the whole app, as its close button
        player = any(kept(t) for t in self.os_window_map.get(os_window_id) or ())
        done = closed(self, os_window_id, *args)
        if player and self.os_window_map: os.kill(os.getpid(), signal.SIGTERM)      # (tabs pulled out don't stay without it)
        return done

    Boss.on_os_window_closed = gone
    TabManager.tab_bar_should_be_visible = property(lambda self: pulled_out(self.os_window_id) or visible(self))

# Tabs selected together (Ctrl+click: one more or less; Shift+click: all from the last to this one), dragged as one.
# All in one window.
picked = {}                  # tab id -> the colors it had
WHITE = 0xeeeeee             # (kitty's for the tab shown)

def joined():
    """No gray gap between two selected tabs side by side."""
    update = TabBar.update

    def drawn(self, data):
        draw = self.draw_func

        def one(draw_data, screen, tab, before, length, index, is_last, extra):
            after = extra.next_tab
            if tab.tab_id in picked and after is not None and after.tab_id in picked: draw_data = draw_data._replace(inactive_bg=color_from_int(WHITE))
            return draw(draw_data, screen, tab, before, length, index, is_last, extra)

        if any(d.tab_id in picked for d in data):      # white means selected: the tab shown, if it isn't, goes gray
            gray = color_as_int(self.draw_data.inactive_bg)
            data = [d._replace(active_bg=gray) if d.is_active and d.tab_id not in picked else d for d in data]
        self.draw_func = one
        try: return update(self, data)
        finally: self.draw_func = draw

    TabBar.update = drawn
anchor = [0]                 # where a Shift+click counts from
begun = [0]                  # the tab the selection began with
SELECTING = GLFW_MOD_SHIFT | GLFW_MOD_CONTROL | (GLFW_MOD_SUPER if sys.platform == "darwin" else 0)

def mark(tabs):
    """These selected, and no others: shown in white in the tab bar, those next to each other as one (joined)."""
    boss, wanted = get_boss(), {t.id: t for t in tabs}
    for i in [i for i in picked if i not in wanted]:
        was = picked.pop(i)
        if (t := boss.tab_for_id(i)) is not None: t.inactive_bg, t.inactive_fg, t.active_bg, t.active_fg = was
    for i, t in wanted.items():
        if i not in picked: picked[i] = (t.inactive_bg, t.inactive_fg, t.active_bg, t.active_fg)
        t.inactive_bg, t.inactive_fg, t.active_bg, t.active_fg = WHITE, 0x101010, WHITE, 0x000000
    for m in boss.all_tab_managers: m.mark_tab_bar_dirty()

def together(tab):
    """The selected tabs this one is among, in the order of their bar ([]: it moves alone)."""
    if tab is None or tab.id not in picked or (manager := tab.tab_manager_ref()) is None: return []
    found = [t for t in manager if t.id in picked]
    return found if len(found) > 1 else []

def select(manager, tab, shift):
    here = {t.id: t for t in manager}
    chosen = [here[i] for i in picked if i in here]
    first = not chosen
    start = here.get(anchor[0]) if chosen else None
    start = start or manager.active_tab
    if shift:
        order = list(manager)
        a, b = sorted((order.index(start or tab), order.index(tab)))
        chosen = order[a:b + 1]
        begun[0] = chosen[0].id      # (a range: it begins with its first)
    else:
        # (the tab shown starts it off, except the player's: that one is moved only when clicked itself)
        if first and manager.active_tab not in (None, tab) and not kept(manager.active_tab): chosen = [manager.active_tab]
        chosen = [t for t in chosen if t is not tab] + ([] if tab in chosen else [tab])
        anchor[0] = tab.id
        if first: begun[0] = (chosen or [tab])[0].id
    if shift and start is not None: anchor[0] = start.id
    mark(chosen)

def side_by_side(manager, tabs, lead):
    """These next to each other, in this order, where the leading one is."""
    order = [t for t in manager.tabs if t is lead or t not in tabs]
    at = order.index(lead); order[at:at + 1] = [t for t in tabs if t in manager.tabs]
    active = manager.active_tab
    for i, t in enumerate(order): manager.swap_tabs(i, manager.tabs.index(t))
    if active is not None: manager._set_active_tab(manager.tabs.index(active), store_in_history=False)
    manager.mark_tab_bar_dirty()

# The tab bar: names centered in room shared out. With more tabs than fit: the player's, a stretch of the others that
# always has the one shown, and a button for a list of them all.
MORE = -101                                  # that button's "tab id" (negative: not a tab to kitty)
NARROWEST, WIDEST, SIDE = 17, 29, 14         # cells for a tab with the gap after it, and for the button then

def named(title, room):
    if len(title) > room:
        title = re.sub(r"^Needle Drop player(?=( \d+)?$)", "Needle Drop", title)
        title = re.sub(r"^music-viz settings(?=( \d+)?$)", "settings", title)
        title = re.sub(r"^settings( \d+)? (\(unsaved\))$", lambda m: f"{m[1] or ''} {m[2]}".strip(), title)
    # (no separator between tabs: each one's cell is its whole slot, so the one lit up meets its neighbors, and there is
    # nowhere between them for a click or a drag to miss. A space each side: kitty trims those around the title)
    return " " + (title if len(title) <= room else title[:max(0, room - 1)] + "…").center(room + 4) + " "

def accent():
    """The theme's accent color, as kitty's tabs take it."""
    try:
        with open(os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "music-viz", "colors"), encoding="utf-8") as f:
            r, g, b = next(l for l in f if l.startswith("MUSICVIZ_ACCENT=")).split("=")[1].split(";")
        return int(r) << 16 | int(g) << 8 | int(b)
    except (OSError, StopIteration, ValueError): return 0x5ef1ff

TABMENU = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tabmenu.py")
LISTING = "music_viz_menu"                                   # marks the window with the list of tabs

covered = {}                 # a list of tabs' window id -> (its tab's id, the layout to go back to, the panes under it)
kept_size = set()            # those panes' ids

def sizes_kept():
    """The panes a list covers stay the size they were: made as big as the whole tab behind it, they'd show their old
    drawing out of place when it closes, until they had made it again."""
    resize = Window.set_geometry

    def sized(self, geometry):
        if self.id not in kept_size: return resize(self, geometry)

    Window.set_geometry = sized

def every_tab(manager):
    """The list of the window's tabs (tabmenu.py), over the one shown: open already, it's closed. A tab of two panes (the
    player's) shows the list alone meanwhile, not the other pane beside it."""
    boss, tab = get_boss(), manager.active_tab
    if tab is None: return
    if picked: mark([])      # the bar's selection ends: the list has its own
    if up := [w for w in tab if w.user_vars.get(LISTING)]:
        for w in up: boss.mark_window_for_close(w)
        return
    own = [w for w in tab if not w.user_vars.get(DOCK)]
    if not own: return
    over = max(own, key=lambda w: w.geometry.bottom - w.geometry.top)      # (the player's: the visualizer, the taller half)
    entries = [text for t in manager for text in (str(t.id), (t.name or t.title).strip())]
    player = next((str(t.id) for t in manager if kept(t)), "0")
    layout = tab.current_layout.name
    new = boss.call_remote_control(over, ("launch", "--type=overlay", f"--match=window_id:{over.id}", f"--var={LISTING}=1",
                                          "python3", "-I", TABMENU, str(tab.id), player, *entries))
    if new and len(own) > 1 and layout != "stack":
        under = {w.id for w in own}
        covered[int(new)] = (tab.id, layout, under)
        kept_size.update(under)
        tab.goto_layout("stack")

def uncover(window_id):
    """The list gone: both panes again."""
    if not (was := covered.pop(window_id, None)): return
    def back(*args):
        kept_size.difference_update(was[2])
        if (tab := get_boss().tab_for_id(was[0])) is None: return
        if tab.current_layout.name == "stack": tab.goto_layout(was[1])
        else: tab.relayout()
    add_timer(back, 0, False)

def on_close(boss, window, data):
    uncover(window.id)

def go_to(window, found):
    """A tab chosen in that list."""
    tab = window.tabref()
    if tab is None or not window.user_vars.get(LISTING) or not found.isdigit(): return
    def go(*args):
        manager = tab.tab_manager_ref()
        if manager is not None and (there := manager.tab_for_id(int(found))) is not None: manager.set_active_tab(there)
    add_timer(go, 0.05, False)

def change(window, asked):
    """A tab renamed, or tabs deleted, in that list."""
    boss, tab = get_boss(), window.tabref()
    words = asked.split(" ", 2) if asked.startswith("rename ") else asked.split()
    if tab is None or not window.user_vars.get(LISTING) or (manager := tab.tab_manager_ref()) is None or len(words) < 2: return
    find = lambda i: manager.tab_for_id(int(i)) if i.isdigit() else None
    if words[0] == "rename" and len(words) == 3:
        if (t := find(words[1])) is not None and not SETTINGS_NAME.fullmatch(t.name or ''): t.set_title(words[2])
        return

    def gone(*args):      # (after the message is read: the list may go with its tab)
        for t in [t for i in words[1:] if (t := find(i)) is not None and not kept(t)]:
            if form := next((w for w in t if w.user_vars.get("music_viz_form")), None):      # the settings ask first, if unsaved
                manager.set_active_tab(t); form.write_to_child(b"\x1b[999~"); t.set_active_window(form)
            else: boss.close_tab_no_confirm(t)
    add_timer(gone, 0.05, False)

def drag_from(window, asked):
    """Tabs dragged off that list (the mouse still held): kitty's own tab drag from here, as from the bar."""
    boss, tab, words = get_boss(), window.tabref(), asked.split()[1:]
    if tab is None or not window.user_vars.get(LISTING) or not all(w.isdigit() for w in words) or len(words) < 2: return
    manager = tab.tab_manager_ref()
    if manager is None: return
    lead, *tabs = [manager.tab_for_id(int(w)) for w in words]
    tabs = [t for t in tabs if t is not None]
    if lead is None: return
    mark(tabs if len(tabs) > 1 else [])
    if tabs: begun[0] = next(t.id for t in manager if t in tabs)      # (from the list: the first of them, as they stand)
    set_tab_being_dragged(lead.id, True, 0, 0)
    boss.request_thumbnail(manager.os_window_id, boss.start_tab_drag)

def tab_list(boss):      # Ctrl+Shift+M (map in music-viz)
    window = boss.window_for_dispatch or boss.active_window
    if window is not None and (manager := boss.os_window_map.get(window.os_window_id)) is not None: every_tab(manager)

def fitted(manager):
    """What the bar is to show of these tabs."""
    data, bar = tuple(manager.tab_bar_data), manager.tab_bar
    if not bar.laid_out_once or bar.is_vertical: return data
    tabs, extra = [d for d in data if d.tab_id >= 0], tuple(d for d in data if d.tab_id < 0)
    if not tabs: return data
    columns = bar.screen.columns
    # newly opened tabs (not ones moved here): with the bar full, they stay under "more", though shown, until left
    known, fresh = getattr(bar, "music_viz_known", None), getattr(bar, "music_viz_fresh", set())
    ids = {d.tab_id for d in tabs}
    if known is not None: fresh |= {i for i in ids - known if not hasattr(manager.tab_for_id(i), "music_viz_home")}
    current = next((d.tab_id for d in tabs if d.is_active), 0)
    before = getattr(bar, "music_viz_current", 0)
    if before != current: fresh.discard(before)
    bar.music_viz_known, bar.music_viz_fresh, bar.music_viz_current = ids, fresh & ids, current
    if len(tabs) * NARROWEST <= columns:
        slot = min(WIDEST, columns // len(tabs))
        bar.music_viz_ends = 0
        return tuple(d._replace(title=named(d.title, slot - 7)) for d in tabs) + extra
    first_player = next((d for d in tabs if player(manager.tab_for_id(d.tab_id))), None)
    others = [d for d in tabs if d is not first_player]
    mine = 1 if first_player else 0      # the player's gets as much room as each of the others
    room = columns - SIDE
    fit = max(1, min(len(others), room // NARROWEST - mine))
    slot = max(8, min(WIDEST, room // (fit + mine)))
    active = next((i for i, d in enumerate(others) if d.is_active), None)
    first = getattr(bar, "music_viz_first", 0)
    seen = (active is not None and others[active].tab_id, len(others), columns)
    tucked = current in fresh
    if active is not None and not tucked and seen != getattr(bar, "music_viz_seen", None):      # another tab shown, or closed
        first = min(max(first, active - fit + 1), active)
    bar.music_viz_seen = seen
    bar.music_viz_first = first = max(0, min(first, len(others) - fit))
    if reveal := getattr(bar, "music_viz_reveal", 0):      # just dropped here: in sight
        if (at := next((i for i, d in enumerate(others) if d.tab_id == reveal), None)) is not None:
            bar.music_viz_first = first = max(0, min(max(first, at - fit + 1), at, len(others) - fit))
        bar.music_viz_reveal = 0
    shown = list(range(first, first + fit))
    if active is not None and not tucked and active not in shown: shown[0 if active < first else -1] = active      # (scrolled past: still there)
    hidden = len(others) - len(shown)
    bar.music_viz_ends = next((others[i].tab_id for i in range(shown[-1] + 1, len(others))), 0)
    start = []
    if first_player:
        own = PLAYER_NAME.fullmatch(first_player.title)
        title = f"♫ Player{own[1] or ''}" if own else "♫ " + first_player.title
        if len(title) > slot - 7 and not own: title = title[2:]      # (a name of yours: before the note)
        start = [first_player._replace(title=named(title, slot - 7))]
    more = []
    if hidden:
        more = [tabs[0]._replace(tab_id=MORE, title=f" {'●' if active is not None and active not in shown else '▾'} {hidden} more ", is_active=False, needs_attention=False, inactive_bg=accent(), inactive_fg=0x101010)]
    return tuple(start + [others[i]._replace(title=named(others[i].title, slot - 7)) for i in shown] + more) + extra

def along(boss, step):
    """The stretch of tabs shown moved by one. True: they all fit, so the scroll is left to whatever is under it."""
    window = boss.window_for_dispatch or boss.active_window
    manager = boss.os_window_map.get(window.os_window_id) if window is not None else boss.active_tab_manager
    if manager is None or not any(t.tab_id == MORE for t in manager.tab_bar.tab_extents): return True
    manager.tab_bar.music_viz_first = getattr(manager.tab_bar, "music_viz_first", 0) + step
    manager.mark_tab_bar_dirty()

def misplaced(manager):
    """The window's player isn't its first tab (and nothing is being dragged about)."""
    at = next((i for i, t in enumerate(manager.tabs) if player(t)), 0)
    return at > 0 and not get_tab_being_dragged()[1] and manager.tab_being_dropped is None

def player_first(manager):
    """The bar always shows the player first: so it is, or tabs dropped beside it would land somewhere else."""
    if not misplaced(manager): return
    lead, shown = next(t for t in manager.tabs if player(t)), manager.active_tab
    manager.apply_tab_ordering([lead.id, *(t.id for t in manager.tabs if t is not lead)])
    if shown is not None: manager._set_active_tab(manager.tabs.index(shown), store_in_history=False)
    manager.layout_tab_bar()

def overflowing():
    target = TabBar.tab_insertion_target_at
    # Shift+scroll (mouse_map in music-viz)
    Boss.music_viz_earlier = lambda self: along(self, -1)
    Boss.music_viz_later = lambda self: along(self, 1)
    Boss.music_viz_tabs = lambda self: tab_list(self)
    Boss.music_viz_back = lambda self: back_home(self.window_for_dispatch or self.active_window)      # (musicviz-url.sh)
    Boss.music_viz_full = lambda self: toggle_full(self.window_for_dispatch or self.active_window)      # (and Ctrl+Shift+F11)
    Boss.music_viz_pop = lambda self: pop_player(self.window_for_dispatch or self.active_window)      # (the other players')
    Boss.music_viz_settings = lambda self: open_settings(self.window_for_dispatch or self.active_window)      # (settings.sh)
    # Shift+click is no program's here (mouse_map in music-viz), but the list of tabs'. True: it goes on to it
    Boss.music_viz_shift = lambda self: True if self.window_for_dispatch and self.window_for_dispatch.user_vars.get(LISTING) else None
    # a click in a window (mouse_map in music-viz) ends the selection too. True: the click goes on to what's there
    Boss.music_viz_unpick = lambda self: bool(picked and mark([])) or True

    def update(self):
        if misplaced(self): add_timer(lambda *a: player_first(self), 0, False)
        if self.tab_bar.update(fitted(self)):
            for tab in self.tabs: tab.relayout_borders()

    def before(self, x, y):      # a tab dropped on the button: after what's shown
        found = target(self, x, y)
        return getattr(self, "music_viz_ends", 0) if found == MORE else found

    TabManager.update_tab_bar_data, TabBar.tab_insertion_target_at = update, before

def own_rename():
    """kitty's rename (Ctrl+Shift+Alt+T) with that box: its own took nothing typed for "the default name", which for
    the player's tab is its window's, and Esc didn't leave it."""
    set_title = Boss.set_tab_title

    def asked(self, title=None):
        window = self.window_for_dispatch
        tab = window.tabref() if window else self.active_tab
        if title is not None: return set_title(self, title)
        if tab is None or SETTINGS_NAME.fullmatch(tab.name or ''): return
        ask_name(tab, tab.active_window)

    Boss.set_tab_title = asked

def guard():
    click, close_tab = TabManager.handle_tab_bar_mouse, Boss.close_tab
    buttons()
    numbered()
    own_rename()
    overflowing()
    joined()

    def on_click(self, x, y, button, modifiers, action):
        if button == GLFW_MOUSE_BUTTON_LEFT and action == GLFW_PRESS and self.tab_bar.tab_id_at(int(x), int(y)) > 0:
            self.recent_tab_bar_mouse_events.clear()      # no double click on a tab (kitty's: rename it)
        if button != -1 and not get_tab_being_dragged()[1] and self.tab_bar.tab_id_at(int(x), int(y)) == MORE:
            set_tab_being_dragged()
            if action == GLFW_RELEASE and button in (GLFW_MOUSE_BUTTON_LEFT, GLFW_MOUSE_BUTTON_RIGHT): every_tab(self)
            return
        if button == GLFW_MOUSE_BUTTON_LEFT and action == GLFW_RELEASE and not get_tab_being_dragged()[1]:
            at = self.tab_bar.tab_id_at(int(x), int(y))
            if modifiers & SELECTING and at > 0 and (tab := self.tab_for_id(at)) is not None:
                set_tab_being_dragged()
                return select(self, tab, bool(modifiers & GLFW_MOD_SHIFT))      # (the tab shown stays shown)
            if picked:      # a plain click ends the selection; off the selected tabs, that's all it does
                off = at not in picked
                mark([])
                if off: return set_tab_being_dragged()
        if button not in (GLFW_MOUSE_BUTTON_RIGHT, GLFW_MOUSE_BUTTON_MIDDLE): return click(self, x, y, button, modifiers, action)
        found = self.tab_bar.tab_id_at(int(x), int(y))
        tab = self.tab_for_id(found) if found > 0 else None
        if tab is None or action != GLFW_RELEASE: return
        if button == GLFW_MOUSE_BUTTON_RIGHT: menu(tab)      # (the tab shown stays shown)
        elif not kept(tab): get_boss().close_tab(tab)

    def on_close_tab(self, tab=None):
        target = tab or (self.window_for_dispatch.tabref() if self.window_for_dispatch else None) or self.active_tab
        if not kept(target): return close_tab(self, tab)

    def keeping(close):      # closing one of the player's halves
        def wrapped(self, *args, **kwargs):
            window = self.window_for_dispatch or self.active_window
            if window is None or not player(window.tabref()): return close(self, *args, **kwargs)
        return wrapped

    TabManager.handle_tab_bar_mouse, Boss.close_tab = on_click, on_close_tab
    Boss.close_window = keeping(Boss.close_window)
    Boss.close_window_with_confirmation = keeping(Boss.close_window_with_confirmation)

    def unless_fixed(new):      # Ctrl+Shift+N: no second window over a pinned or screen-filling panel
        def wrapped(self, *args, **kwargs):
            window = self.window_for_dispatch or self.active_window
            if not fixed(window.os_window_id if window else 0): return new(self, *args, **kwargs)
        return wrapped

    Boss.new_os_window = unless_fixed(Boss.new_os_window)
    Boss.new_os_window_with_cwd = unless_fixed(Boss.new_os_window_with_cwd)

def on_load(boss, data):
    if not getattr(Boss, "_music_viz_guard", False): guard(); draggable(); see_through(); sizes_kept(); pop_buttons(); left_full(); close_requests(); asked_first(); Boss._music_viz_guard = True
