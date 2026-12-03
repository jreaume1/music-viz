#!/usr/bin/env bash
# Called by kitty when an open.spotify.com link is clicked: open it in the Spotify app
exec 2>>"${XDG_CACHE_HOME:-$HOME/.cache}/music-viz/click.log"; echo "$(date +%T) $0 $*" >&2
# (via the musicviz-nav Spicetify extension) without changing what's playing.
url=$1
path=$(sed -nE 's#^https://open\.spotify\.com(/(intl-[a-z]+/)?)?((track|album|artist|playlist)/[A-Za-z0-9]+|collection/tracks).*#/\3#p' <<<"$url")
if [[ -n $path ]] && playerctl -l 2>/dev/null | grep -q '^spotify' \
   && [[ $(curl -fs --max-time 1 "http://127.0.0.1:8974/alive") == 1 ]] \
   && [[ $(curl -fs --max-time 2 "http://127.0.0.1:8974/push?path=$path") == ok ]]; then      # (only with the extension there to open it)
  "$(dirname "$(readlink -f "$0")")/focus-app.sh" spotify
else
  xdg-open "$url"    # Spotify not running / not a page we handle: fall back to browser
fi
