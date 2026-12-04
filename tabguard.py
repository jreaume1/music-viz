"""Loaded into the panel's kitty (a watcher, see music-viz): a right click on a tab opens a menu to rename or delete it,
a middle click deletes it. The player's tab can be renamed, but not closed by a click or a key (the panel's close
button still closes the panel). While the panel is pinned, maximized or fullscreen, no new kitty window is made."""
import os

from kitty.boss import Boss
from kitty.fast_data_types import (GLFW_MOUSE_BUTTON_MIDDLE, GLFW_MOUSE_BUTTON_RIGHT, GLFW_RELEASE, WINDOW_FULLSCREEN, WINDOW_MAXIMIZED, get_boss,
                                  get_os_window_size)
from kitty.tabs import TabManager

SETTINGS = ("music-viz settings", "settings (unsaved)")      # its name says how it stands (settings.py): not renamed
open_menus = set()                                           # tabs with a menu or the rename box up

def kept(tab):      # the player's, whatever it's called now: it has the window session.conf names nowplaying
    return tab is not None and any(w.override_title == "nowplaying" for w in tab)

def menu(tab):
    """Over the tab: rename it, delete it, or leave it be."""
    boss, key = get_boss(), tab.id
    if key in open_menus: return
    name = (tab.name or tab.title).strip()
    found = lambda: next((t for m in boss.all_tab_managers for t in m if t.id == key), None)

    def renamed(new):
        open_menus.discard(key)
        if new.strip() and (t := found()) is not None: t.set_title(new.strip())      # (empty or Esc: as it was)

    def chosen(answer):
        open_menus.discard(key)
        if (t := found()) is None: return
        if answer == "r":
            open_menus.add(key)
            boss.get_line("New name for this tab (empty: leave it):", renamed, window=t.active_window, initial_value=name, window_title="Rename tab")
        elif answer == "d" and not kept(t): boss.close_tab_no_confirm(t)

    choices = ([] if name in SETTINGS else ["r;green:Rename"]) + ([] if kept(tab) else ["d;red:Delete"]) + ["c;yellow:Cancel"]
    open_menus.add(key)
    boss.choose(f"Tab: {name}", chosen, *choices, window=tab.active_window, default="c", title="Tab")

def fixed(os_window_id):
    """Pinned (KWin's rule for the panel's window class, which a new window would get too; on macOS, a kitty panel),
    maximized or fullscreen."""
    if os.environ.get("MUSICVIZ_PINNED") == "1": return True
    try:
        rules = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "kwinrulesrc")
        with open(rules, encoding="utf-8") as f:
            if "wmclass=pinned-music" in f.read().splitlines(): return True
    except (OSError, UnicodeDecodeError): pass
    size = get_os_window_size(os_window_id) if os_window_id else None
    return bool(size) and size.get("state") in (WINDOW_FULLSCREEN, WINDOW_MAXIMIZED)

def guard():
    click, close_tab = TabManager.handle_tab_bar_mouse, Boss.close_tab

    def on_click(self, x, y, button, modifiers, action):
        if button not in (GLFW_MOUSE_BUTTON_RIGHT, GLFW_MOUSE_BUTTON_MIDDLE): return click(self, x, y, button, modifiers, action)
        found = self.tab_bar.tab_id_at(int(x), int(y))
        tab = self.tab_for_id(found) if found > 0 else None
        if tab is None or action != GLFW_RELEASE: return
        if button == GLFW_MOUSE_BUTTON_RIGHT: self.set_active_tab(tab); menu(tab)
        elif not kept(tab): get_boss().close_tab(tab)

    def on_close_tab(self, tab=None):
        target = tab or (self.window_for_dispatch.tabref() if self.window_for_dispatch else None) or self.active_tab
        if not kept(target): return close_tab(self, tab)

    def keeping(close):      # closing one of the player's halves
        def wrapped(self, *args, **kwargs):
            window = self.window_for_dispatch or self.active_window
            if window is None or not kept(window.tabref()): return close(self, *args, **kwargs)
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
    if not getattr(Boss, "_music_viz_guard", False): guard(); Boss._music_viz_guard = True
