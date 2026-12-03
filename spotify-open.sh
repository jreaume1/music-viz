#!/usr/bin/env bash
# Called by kitty when an open.spotify.com link is clicked: open it in the Spotify app
exec 2>>"${XDG_CACHE_HOME:-$HOME/.cache}/music-viz/click.log"; echo "$(date +%T) $0 $*" >&2
# (via the musicviz-nav Spicetify extension) without changing what's playing. The desktop app comes first: running, or
# started for it. The browser only when Spotify's web player is the one you're using (it plays there, or is paused
# there and the app isn't playing), or when there's no app to open it in.
D=$(dirname "$(readlink -f "$0")")
url=$1
path=$(sed -nE 's#^https://open\.spotify\.com(/(intl-[a-z]+/)?)?((track|album|artist|playlist)/[A-Za-z0-9]+|collection/tracks).*#/\3#p' <<<"$url")
web() { if [[ $OSTYPE == darwin* ]]; then open "$url"; else xdg-open "$url"; fi; exit 0; }
alive() { [[ $(curl -fs --max-time 1 "http://127.0.0.1:8974/alive") == 1 ]]; }
push() { [[ -n $path ]] && alive && [[ $(curl -fs --max-time 2 "http://127.0.0.1:8974/push?path=$path") == ok ]]; }
app_open() { playerctl -l 2>/dev/null | grep -q '^spotify'; }
[[ -n $path ]] || web      # not a page the app's extension opens
# the web player in use, and the app not playing: the page goes there
if [[ $(playerctl -p spotify status 2>/dev/null) != Playing ]] && python3 -I "$D/focus-tab.py" --using spotify-web; then web; fi
if app_open; then push && exec "$D/focus-app.sh" spotify; web; fi      # (without the extension it can't: the browser)
# not running: started, and the page opened in it once its extension answers (15 s at most)
if command -v spotify >/dev/null; then setsid -f spotify >/dev/null 2>&1
elif command -v flatpak >/dev/null && flatpak info com.spotify.Client >/dev/null 2>&1; then setsid -f flatpak run com.spotify.Client >/dev/null 2>&1
else web; fi
for _ in $(seq 30); do sleep 0.5; app_open && alive && break; done
sleep 1      # (the extension answers a moment before the app takes pages)
push && exec "$D/focus-app.sh" spotify
"$D/focus-app.sh" spotify      # no extension: the app, without that page
