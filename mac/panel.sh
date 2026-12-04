#!/bin/sh
# The pinned panel's first window (see pin.py). kitty's panels don't read session files, so this makes the
# two windows of session.conf itself, then shows the now-playing panel.
k() { kitten @ --to "$KITTY_LISTEN_ON" "$@" >/dev/null; }
k set-window-title --match "id:$KITTY_WINDOW_ID" nowplaying
k set-tab-title "Needle Drop player"      # (not named after the pane clicked last)
k launch --title cava --location=hsplit --bias=59 "$MUSICVIZ_SHARE/cava-loop.sh"
[ "${MUSICVIZ_START_TERMINAL-}" = on ] && k launch --type=tab --tab-title terminal --cwd="$HOME"      # (shown, as in a window)
python3 -I "$MUSICVIZ_SHARE/mac/pin.py" refocus </dev/null >/dev/null 2>&1 &
exec "$MUSICVIZ_SHARE/nowplaying.sh"
