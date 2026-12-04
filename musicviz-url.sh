#!/usr/bin/env bash
# Handles links from the now-playing panel (dispatched by kitty open-actions):
exec 2>>"${XDG_CACHE_HOME:-$HOME/.cache}/music-viz/click.log"; echo "$(date +%T) $0 $*" >&2
#   musicviz://focus/<player>?hint=<text>   jump to the player (browsers: the playing tab)
#   musicviz://open/<player>?url=<https>    open a page in the SAME browser that's playing
#   musicviz://ctl/<player>?cmd=previous|play-pause|next
#   musicviz://seek/<player>?pos=<seconds>
#   musicviz://vol/<player>?pct=<0-100>&site=<sc|yt|>
#   musicviz://launch/<source>              a source's button (sources.py; browser: see browser.py)
#   musicviz://pop/toggle|close
#   musicviz://view/player|visualizer       only show that half of the panel (again: both)
#   musicviz://theme/<name>                  switch the running panel to that theme, and keep it (visualizer.py)
#   musicviz://reveal/<player>?path=<file or dir/>
#   musicviz://settings/panel                edit the config (settings.sh)
#   musicviz://term/new                      a terminal (your shell) in a new tab of the panel's window
#   musicviz://help/<player>[?page=spotify]  the page about the browser script, in the browser that plays (the panel's
#                                            hint), or about the Spotify extension
#   musicviz://scnav/<player>?cmd=track|artist&url=<fallback>&hint=<title>
url=$1; D=$(dirname "$(readlink -f "$0")")
action=$(sed -nE 's#^musicviz://([a-z]+)/.*#\1#p' <<<"$url")
player=$(sed -nE 's#^musicviz://[a-z]+/([A-Za-z0-9._-]+).*#\1#p' <<<"$url")
param() { sed -nE "s#.*[?&]$1=([^&]*).*#\\1#p" <<<"$url" |
  python3 -Ic 'import sys,urllib.parse;print(urllib.parse.unquote(sys.stdin.read().strip()))'; }
case $player in
  spotify*)  cls=spotify ;;
  chromium*) cls='chrom' ;;
  firefox*)  cls=firefox ;;
  brave*)    cls=brave ;;
  vlc*)      cls=vlc ;;
  elisa*)    cls=elisa ;;
  *)         cls=${player%%.*} ;;
esac
# the program that plays, from its process: Zen and LibreWolf call their players firefox. Pages open in it, its window
# comes forward (no /proc on macOS: the player's name only)
exe=""
if [[ -n $player && $action != view && -d /proc ]]; then
  pid=$(busctl --user status "org.mpris.MediaPlayer2.$player" 2>/dev/null | sed -n 's/^PID=\([0-9]*\)$/\1/p')
  [[ -n $pid ]] && exe=$(readlink -f "/proc/$pid/exe" 2>/dev/null)
  case ${exe##*/} in zen*) cls=zen ;; librewolf*) cls=librewolf ;; esac
fi
in_player() {   # open $1 in a new tab of the browser that plays, else as $2 says (default: the default browser)
  [[ $OSTYPE == darwin* ]] && { player-app "$player" "$1"; return; }      # (mac/bin: the app that plays)
  case ${exe##*/} in
    firefox*|zen*|librewolf*) setsid -f "$exe" --new-tab "$1" >/dev/null 2>&1 ;;
    chrom*|chrome|brave*|msedge|vivaldi*|opera*) setsid -f "$exe" "$1" >/dev/null 2>&1 ;;
    *) case ${2-} in
         firefox) setsid -f firefox --new-tab "$1" >/dev/null 2>&1 ;;
         chromium) setsid -f "$(command -v chromium || echo chromium-browser)" "$1" >/dev/null 2>&1 ;;
         *) if [[ $OSTYPE == darwin* ]]; then open "$1"; else setsid -f xdg-open "$1" >/dev/null 2>&1; fi ;;
       esac ;;
  esac; }

# popped out, filling the screen and nothing playing: what's opened goes over the panel
run=${XDG_RUNTIME_DIR:-/tmp}/music-viz-panel${MUSICVIZ_EXTRA:+-extra-$MUSICVIZ_EXTRA}
[[ ( $action == launch || $action == focus ) && -e $run/big && -e $run/popped && ! -s $run/now ]] && python3 -I "$D/pin.py" under

case $action in
  ctl)    # transport buttons
    cmd=$(param cmd); : > "$run/acted"      # (a paused track you're using stays: nowplaying.sh)
    case $cmd in previous|next|play-pause) playerctl -p "$player" "$cmd" ;; esac ;;
  seek)   # progress bar click: jump to <pos> seconds
    pos=$(param pos)
    if [[ $pos =~ ^[0-9]+$ ]]; then
      playerctl -p "$player" position "$pos"; : > "$run/acted"
      # tell the panel (it estimates SoundCloud progress itself)
      echo "$pos" > "${XDG_CACHE_HOME:-$HOME/.cache}/music-viz/seek-$player"
    fi ;;
  vol)    # volume slider click
    "$D/volume.sh" set "$player" "$(param pct)" "$(param site)" ;;
  focus)
    # 1) ask the player itself to raise: browsers switch to the exact tab that's playing
    busctl --user call "org.mpris.MediaPlayer2.$player" /org/mpris/MediaPlayer2 \
      org.mpris.MediaPlayer2 Raise >/dev/null 2>&1 && sleep 0.3
    # 2) Wayland won't let the app steal focus itself, so have KWin raise its window
    [[ -n $cls ]] && exec "$D/focus-app.sh" "$cls" "$(param hint)" ;;
  scnav)  # SoundCloud: navigate the PLAYING tab in-app (userscript), music keeps going
    cmd=$(param cmd); fallback=$(param url)
    if [[ $(curl -fs --max-time 1 "http://127.0.0.1:8974/alive?ch=sc") == 1 ]] &&
       [[ $(curl -fs --max-time 1 "http://127.0.0.1:8974/push?ch=sc&cmd=$cmd") == ok ]]; then
      busctl --user call "org.mpris.MediaPlayer2.$player" /org/mpris/MediaPlayer2 \
        org.mpris.MediaPlayer2 Raise >/dev/null 2>&1; sleep 0.3
      exec "$D/focus-app.sh" "$cls" "$(param hint)"
    fi
    # userscript not installed / tab not found: old behaviour (new tab)
    [[ -n $fallback ]] && exec "$0" "musicviz://open/$player?url=$(python3 -Ic 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1],safe=""))' "$fallback")"
    exec "$0" "musicviz://focus/$player?hint=$(param hint)" ;;
  view)
    [[ -n ${KITTY_LISTEN_ON-} ]] || exit
    case $player in player | visualizer) ;; *) exit ;; esac      # (the panes' titles: see session.conf)
    k() { kitten @ --to "$KITTY_LISTEN_ON" "$@" >/dev/null; }
    exec 8>"$run/view.lock"; flock 8      # quick clicks: one toggle after the other, never both from the same state
    pid=$(cat "$run/pid" 2>/dev/null); [[ $pid =~ ^[0-9]+$ ]] || pid=""
    poke() { [[ -n $pid ]] && kill -USR1 "$pid" 2>/dev/null; }
    lines() {   # of the player's panes (the tab clicked in): "<rows> <cava's rows> <id> <cava's id> <tab id>"
      kitten @ --to "$KITTY_LISTEN_ON" ls 2>/dev/null | python3 -Ic '
import json, sys
two, here = sys.argv[1], sys.argv[2]
found = [(t, {w["title"]: w for w in t["windows"]}) for o in json.load(sys.stdin) for t in o["tabs"]]
found = [(t, w) for t, w in found if "nowplaying" + two in w and "cava" + two in w]
found.sort(key=lambda f: not any(str(w["id"]) == here for w in f[0]["windows"]))
if found:
    t, w = found[0]; top, low = w["nowplaying" + two], w["cava" + two]
    print(top["lines"], low["lines"], top["id"], low["id"], t["id"])' "${MUSICVIZ_EXTRA:+2}" "${KITTY_WINDOW_ID-}"; }
    read -r _ _ top_id low_id tab_id <<<"$(lines)"; [[ $tab_id =~ ^[0-9]+$ ]] || exit
    was=$(cat "$run/view" 2>/dev/null); now=$player; [[ $was == "$player" ]] && now=""      # "": both
    [[ -z $was ]] && lines > "$run/split"      # their heights while both show
    top="" bottom=""; [[ -f $run/split ]] && read -r top bottom _ < "$run/split"
    # A pane that changes size would show its old drawing out of place until it has made the new one (kitty keeps it at
    # the top, and moves its pictures). So each one that's about to be seen gets the new one ready first, for the height
    # it's going to have (nowplaying.sh into a file, which it prints as it gets that size; visualizer.py keeps cava's output)
    rm -f "$run"/ahead* "$run/frame"; wait_for=()
    if [[ -n $top ]]; then
      full=$((top + bottom + 1)); [[ -f $run/full ]] && read -r full < "$run/full"
      if [[ $now != visualizer ]]; then
        h=$top; [[ -n $now ]] && h=$full; printf '%s %s\n' "$h" "$now" > "$run/ahead"; wait_for+=("$run/ahead-done"); poke; fi
      if [[ $now != player && -e $run/cava-on ]]; then
        h=$bottom; [[ -n $now ]] && h=$full; printf '%s %s\n' "$h" "$now" > "$run/ahead-cava"; wait_for+=("$run/ahead-cava-done"); fi
    fi
    for ((n = 0; n < 50; n++)); do      # half a second at most
      ready=1; for f in "${wait_for[@]}"; do [[ -e $f ]] || ready=""; done; [[ -n $ready ]] && break; sleep 0.01; done
    if [[ -z $now ]]; then rm -f "$run/view"; k goto-layout --match "id:$tab_id" splits
    else
      alone=$top_id; [[ $now == visualizer ]] && alone=$low_id
      printf '%s' "$now" > "$run/view"; k focus-window --match "id:$alone"; k goto-layout --match "id:$tab_id" stack
    fi
    if [[ -n $was && -n $now ]]; then      # from one alone to the other: its size stays, so it's printed from here
      tty=$(cat "$run/tty" 2>/dev/null); [[ -s $run/frame && -c $tty ]] && cat "$run/frame" > "$tty"; fi
    rm -f "$run/ahead" "$run/ahead-done"      # (visualizer.py removes its own)
    poke      # the icons, at once
    if [[ -n $now ]]; then read -r h _ <<<"$(lines)"; [[ $h =~ ^[0-9]+$ ]] && printf '%s\n' "$h" > "$run/full"; fi ;;      # (a pane alone: how high)
  theme)  # the theme menu under the visualizer: music-viz writes the colors the panel's scripts watch
    [[ -n ${MUSICVIZ_LAUNCHER-} && -f $MUSICVIZ_LAUNCHER ]] || exit 1
    exec bash "$MUSICVIZ_LAUNCHER" --set-theme "$player" ;;
  pop)    # top right icons: close the panel; pop it out / put it back
    [[ $player == tab ]] && exec kitten @ --to "$KITTY_LISTEN_ON" close-tab --match "window_id:$KITTY_WINDOW_ID"      # a second player's close button
    [[ $player == full ]] && exec kitten @ --to "$KITTY_LISTEN_ON" action --match "id:$KITTY_WINDOW_ID" music_viz_full
    [[ $player == player ]] && exec kitten @ --to "$KITTY_LISTEN_ON" action --match "id:$KITTY_WINDOW_ID" music_viz_pop      # another player's pop button
    if [[ $player == close ]]; then
      : > "$run/close-asked"; exit      # tabguard.py closes: asking first about unsaved settings, and other windows
    fi
    [[ -n ${KITTY_LISTEN_ON-} ]] && kitten @ --to "$KITTY_LISTEN_ON" action --match "id:$KITTY_WINDOW_ID" music_viz_back >/dev/null 2>&1 && exit      # the player, dragged out: back
    exec python3 -I "$D/pin.py" toggle ;;
  launch) # idle-screen buttons: start (or bring forward) a music source (sources.py: what its button does)
    how=$(python3 -I "$D/sources.py" get "$player" open 2>/dev/null); [[ -n $how ]] || how=$player
    read -r kind arg cls2 <<<"$how"
    case $kind in
      spotify)   # the desktop app, running or started; the web player only if that's the Spotify you're using
        if pgrep -f 'com.spotify.Client|/spotify( |$)|Spotify.app' >/dev/null && busctl --user list 2>/dev/null | grep -q org.mpris.MediaPlayer2.spotify; then
          exec "$D/focus-app.sh" spotify
        fi
        python3 -I "$D/focus-tab.py" --using spotify-web && "$D/focus-tab.py" spotify-web && exit      # (playing, or paused there)
        if command -v spotify >/dev/null; then setsid -f spotify >/dev/null 2>&1; sleep 1; exec "$D/focus-app.sh" spotify
        elif command -v flatpak >/dev/null && flatpak info com.spotify.Client >/dev/null 2>&1; then
          setsid -f flatpak run com.spotify.Client >/dev/null 2>&1; sleep 1; exec "$D/focus-app.sh" spotify; fi
        "$D/focus-tab.py" spotify-web && exit      # no desktop app: the web player
        exec python3 -I "$D/browser.py" open https://open.spotify.com/ ;;
      soundcloud)   # its tab, else open the last played track's page
        "$D/focus-tab.py" soundcloud && exit
        [[ $(curl -fs --max-time 0.5 "http://127.0.0.1:8974/alive?ch=sc") == 1 ]] && exec python3 -I "$D/browser.py" focus soundcloud
        mvc=${XDG_CACHE_HOME:-$HOME/.cache}/music-viz
        sc=$(sed -n 4p "$mvc/sc-last" 2>/dev/null); [[ $sc == https://soundcloud.com/* ]] || sc=https://soundcloud.com/discover
        exec python3 -I "$D/browser.py" open "$sc" ;;
      elisa)      pgrep -x elisa >/dev/null || { setsid -f elisa >/dev/null 2>&1; sleep 0.8; }
                  exec "$D/focus-app.sh" elisa ;;
      browser|firefox) exec python3 -I "$D/browser.py" open ;;      # (firefox: the panel of an older version)
      youtube)    "$D/focus-tab.py" youtube && exit
                  exec python3 -I "$D/browser.py" open https://www.youtube.com/ ;;
      site)       # a web player: its tab, else its page
        "$D/focus-tab.py" "$player" && exit
        [[ $arg =~ ^https://[A-Za-z0-9.-]+(/|$) ]] && exec python3 -I "$D/browser.py" open "$arg" ;;
      app)        # an app: brought forward, started first if it isn't running (macOS: its bundle id)
        if [[ $OSTYPE == darwin* ]]; then
          if [[ $arg == *.* ]]; then exec open -b "$arg"; else exec open -a "$arg"; fi
        fi
        command -v "$arg" >/dev/null || exit 1
        pgrep -x "${arg##*/}" >/dev/null || { setsid -f "$arg" >/dev/null 2>&1; sleep 0.8; }
        exec "$D/focus-app.sh" "${cls2:-${arg##*/}}" ;;
      command)    # anything: the rest of the line, as written in the .source file
        setsid -f bash -c "${how#command}" >/dev/null 2>&1 ;;
    esac ;;
  reveal) # local file -> show it in Dolphin; folder (trailing /) -> open it
    path=$(param path)
    if [[ $path == */ && -d $path ]]; then setsid -f dolphin --new-window "$path" >/dev/null 2>&1
    elif [[ -e $path ]]; then setsid -f dolphin --new-window --select "$path" >/dev/null 2>&1; fi
    sleep 0.8; exec "$D/focus-app.sh" dolphin ;;
  term)   # the terminal button: your shell, in a tab of its own (closed with exit, Ctrl+D, Ctrl+Shift+Q or from the menu a right click on its tab opens)
    [[ -n ${KITTY_LISTEN_ON-} ]] || exit 1
    kitten @ --to "$KITTY_LISTEN_ON" launch --type=tab ${KITTY_WINDOW_ID:+--match=window_id:$KITTY_WINDOW_ID} --tab-title terminal --cwd="$HOME" >/dev/null ;;
  settings)   # the gear at the top right: the config in an editor, in a tab of the panel's window
    exec "$D/settings.sh" ;;
  help)   # the hint under the track: the page about the browser script, in the browser that plays, to install it there; Spotify: about its extension
    if [[ $(param page) == spotify ]]; then      # (in the default browser: Spotify isn't one)
      page=http://127.0.0.1:8974/help/spotify
      if [[ $OSTYPE == darwin* ]]; then open "$page"; else setsid -f xdg-open "$page" >/dev/null 2>&1; fi; exit 0; fi
    in_player http://127.0.0.1:8974/help
    sleep 0.6; [[ -n $cls ]] && exec "$D/focus-app.sh" "$cls" ;;
  open)
    target=$(param url)
    [[ $target =~ ^https://[A-Za-z0-9.-]+/ ]] || exit 1
    [[ $OSTYPE == darwin* ]] && exec player-app "$player" "$target"      # (mac/bin)
    case $player in firefox*) in_player "$target" firefox ;; chromium*) in_player "$target" chromium ;; *) in_player "$target" ;; esac
    sleep 0.6; [[ -n $cls ]] && exec "$D/focus-app.sh" "$cls" ;;
esac
