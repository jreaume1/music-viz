"""A kitten that pops the pinned panel out on macOS, and puts it back (mac/pin.py runs it with kitten @ kitten).
It runs inside the panel's kitty, and moves the running panel (player and visualizer) between its windows:
  popout.py out <x> <y> <w> <h>       into an ordinary window with a titlebar, in front: it can be moved, resized
                                      and made fullscreen (the green button), and other windows can go over it
                                      x, y: where its inside goes, in points from the top left of the main screen
  popout.py home <panel settings...>  back into a panel on the desktop (settings as for kitten panel)
"""
import ctypes, ctypes.util
from kittens.tui.handler import result_handler

def main(args): pass

RESIZABLE, FULLSCREEN = 8, 1 << 14     # NSWindowStyleMask

def window(os_window_id):
    """call(selector, *args, types=..., res=...) on the NSWindow of the OS window: kitty can't make a window in its
    panel process resizable, so this goes through the Objective-C runtime. None if it can't."""
    from kitty.fast_data_types import cocoa_window_id
    try:
        objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
        objc.objc_getClass.restype = objc.sel_registerName.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = objc.sel_registerName.argtypes = [ctypes.c_char_p]
        send = objc.objc_msgSend
        def msg(obj, sel, *args, types=(), res=ctypes.c_void_p):
            send.restype, send.argtypes = res, [ctypes.c_void_p, ctypes.c_void_p, *types]
            return send(obj, objc.sel_registerName(sel), *args)
        app = msg(objc.objc_getClass(b"NSApplication"), b"sharedApplication")
        win = msg(app, b"windowWithWindowNumber:", cocoa_window_id(os_window_id), types=(ctypes.c_long,))
    except (OSError, AttributeError, TypeError, ValueError): return None
    return (lambda sel, *args, **kw: msg(win, sel, *args, **kw)) if win else None

def style(call): return call(b"styleMask", res=ctypes.c_ulong)

def ours(boss):
    """The OS window the panel is in now."""
    return next((w.os_window_id for w in boss.all_windows if w.title == "nowplaying"), None)

def home(boss, settings):
    new = boss.call_remote_control(None, ("launch", "--type=os-panel", *(f"--os-panel={s}" for s in settings),
                                          "--title=music-viz-placeholder", "--keep-focus", "sleep", "60"))
    boss.call_remote_control(None, ("detach-tab", "--match", "title:^nowplaying$", "--target-tab", f"window_id:{new}"))
    boss.call_remote_control(None, ("close-window", "--match", f"id:{new}"))

@result_handler(no_ui=True)
def handle_result(args, answer, target_window_id, boss):
    from kitty.fast_data_types import add_timer, focus_os_window, set_os_window_pos, set_os_window_size, toggle_fullscreen
    cmd, rest = args[1], args[2:]
    o = ours(boss)
    if o is None: return
    call = window(o)
    if cmd == "out":
        x, y, w, h = map(int, rest[:4])
        boss.call_remote_control(None, ("detach-tab", "--match", "title:^nowplaying$"))
        o = ours(boss); call = window(o)
        if call: call(b"setStyleMask:", style(call) | RESIZABLE, types=(ctypes.c_ulong,))
        set_os_window_size(o, w, h); set_os_window_pos(o, x, y); focus_os_window(o, True)
        if rest[4:] == ["full"]: toggle_fullscreen(o)
    elif cmd == "home":
        if call and style(call) & FULLSCREEN:       # leave fullscreen first (it takes a moment)
            call(b"toggleFullScreen:", None, types=(ctypes.c_void_p,))
            add_timer(lambda *_: home(boss, rest), 1.0, False)
        else: home(boss, rest)
