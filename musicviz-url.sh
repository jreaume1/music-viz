#!/usr/bin/env bash
# Handles links from the now-playing panel (dispatched by kitty open-actions):
exec 2>>"${XDG_CACHE_HOME:-$HOME/.cache}/music-viz/click.log"; echo "$(date +%T) $0 $*" >&2
#   musicviz://focus/<player>?hint=<text>   jump to the player (browsers: the playing tab)
#   musicviz://open/<player>?url=<https>    open a page in the SAME browser that's playing
#   musicviz://ctl/<player>?cmd=previous|play-pause|next
#   musicviz://seek/<player>?pos=<seconds>
#   musicviz://vol/<player>?pct=<0-100>&site=<sc|yt|>
#   musicviz://launch/spotify|soundcloud|youtube|elisa|browser   (browser: see browser.py)
#   musicviz://pop/toggle|close
#   musicviz://view/player|visualizer       only show that half of the panel (again: both)
#   musicviz://theme/<name>                  switch the running panel to that theme, and keep it (visualizer.py)
#   musicviz://reveal/<player>?path=<file or dir/>
#   musicviz://settings/panel                edit the config (settings.sh)
#   musicviz://help/<player>                 the page about the browser scripts, in the browser that plays (the panel's hint)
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

# popped out, filling the screen and nothing playing: what's opened goes over the panel
run=${XDG_RUNTIME_DIR:-/tmp}/music-viz-panel
[[ ( $action == launch || $action == focus ) && -e $run/big && -e $run/popped && ! -s $run/now ]] && python3 -I "$D/pin.py" under

case $action in
  ctl)    # transport buttons
    cmd=$(param cmd)
    case $cmd in previous|next|play-pause) playerctl -p "$player" "$cmd" ;; esac ;;
  seek)   # progress bar click: jump to <pos> seconds
    pos=$(param pos)
    if [[ $pos =~ ^[0-9]+$ ]]; then
      playerctl -p "$player" position "$pos"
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
    case $player in player) title=nowplaying ;; visualizer) title=cava ;; *) exit ;; esac      # (see session.conf)
    k() { kitten @ --to "$KITTY_LISTEN_ON" "$@" >/dev/null; }
    if [[ $(cat "$run/view" 2>/dev/null) == "$player" ]]; then rm -f "$run/view"; k goto-layout splits
    else printf '%s' "$player" > "$run/view"; k focus-window --match "title:^$title\$"; k goto-layout stack; fi ;;
  theme)  # the theme menu under the visualizer: music-viz writes the colors the panel's scripts watch
    [[ -n ${MUSICVIZ_LAUNCHER-} && -f $MUSICVIZ_LAUNCHER ]] || exit 1
    exec bash "$MUSICVIZ_LAUNCHER" --set-theme "$player" ;;
  pop)    # top right icons: close the panel; pop it out / put it back
    if [[ $player == close ]]; then
      pid=$(cat "$run/kitty" 2>/dev/null)
      comm=$(ps -o comm= -p "$pid"); comm=${comm##*/}      # (macOS: its whole path, kitty-quick-access for a panel)
      [[ $pid =~ ^[0-9]+$ && $comm == kitty* ]] && kill "$pid"
      exit
    fi
    exec python3 -I "$D/pin.py" toggle ;;
  launch) # idle-screen buttons: start (or bring forward) a music source
    case $player in
      spotify)
        if pgrep -f 'com.spotify.Client|/spotify( |$)' >/dev/null && busctl --user list | grep -q org.mpris.MediaPlayer2.spotify; then
          exec "$D/focus-app.sh" spotify
        fi
        "$D/focus-tab.py" spotify && exit      # its web player
        if command -v spotify >/dev/null; then setsid -f spotify >/dev/null 2>&1; else setsid -f flatpak run com.spotify.Client >/dev/null 2>&1; fi ;;
      soundcloud)   # its tab, else open the last played track's page; the panel shows its details
        "$D/focus-tab.py" soundcloud && exit
        [[ $(curl -fs --max-time 0.5 "http://127.0.0.1:8974/alive?ch=sc") == 1 ]] && exec python3 -I "$D/browser.py" focus soundcloud
        mvc=${XDG_CACHE_HOME:-$HOME/.cache}/music-viz; touch "$mvc/sc-load"
        sc=$(sed -n 4p "$mvc/sc-last" 2>/dev/null); [[ $sc == https://soundcloud.com/* ]] || sc=https://soundcloud.com/discover
        exec python3 -I "$D/browser.py" open "$sc" ;;
      elisa)      pgrep -x elisa >/dev/null || { setsid -f elisa >/dev/null 2>&1; sleep 0.8; }
                  exec "$D/focus-app.sh" elisa ;;
      browser|firefox) exec python3 -I "$D/browser.py" open ;;      # (firefox: the panel of an older version)
      youtube)    "$D/focus-tab.py" youtube && exit
                  exec python3 -I "$D/browser.py" open https://www.youtube.com/ ;;
    esac ;;
  reveal) # local file -> show it in Dolphin; folder (trailing /) -> open it
    path=$(param path)
    if [[ $path == */ && -d $path ]]; then setsid -f dolphin --new-window "$path" >/dev/null 2>&1
    elif [[ -e $path ]]; then setsid -f dolphin --new-window --select "$path" >/dev/null 2>&1; fi
    sleep 0.8; exec "$D/focus-app.sh" dolphin ;;
  settings)   # the gear at the top right: the config in an editor, in a tab of the panel's window
    exec "$D/settings.sh" ;;
  help)   # the hint under the track: the page about the browser scripts, in the browser that plays, to install them there
    page=http://127.0.0.1:8974/help
    pid=$(busctl --user status "org.mpris.MediaPlayer2.$player" 2>/dev/null | sed -n 's/^PID=\([0-9]*\)$/\1/p')
    exe=$(readlink -f "/proc/$pid/exe" 2>/dev/null)
    case ${exe##*/} in
      firefox*|zen*|librewolf*) setsid -f "$exe" --new-tab "$page" >/dev/null 2>&1; [[ ${exe##*/} == zen* ]] && cls=zen ;;
      chrom*|chrome|brave*|msedge|vivaldi*|opera*) setsid -f "$exe" "$page" >/dev/null 2>&1 ;;
      *) if [[ $OSTYPE == darwin* ]]; then open "$page"; else setsid -f xdg-open "$page" >/dev/null 2>&1; fi ;;      # (macOS: no /proc)
    esac
    sleep 0.6; [[ -n $cls ]] && exec "$D/focus-app.sh" "$cls" ;;
  open)
    target=$(param url)
    [[ $target =~ ^https://[A-Za-z0-9.-]+/ ]] || exit 1
    [[ $OSTYPE == darwin* ]] && exec player-app "$player" "$target"      # (mac/bin)
    case $player in
      firefox*)  setsid -f firefox --new-tab "$target" >/dev/null 2>&1 ;;
      chromium*) setsid -f "$(command -v chromium || echo chromium-browser)" "$target" >/dev/null 2>&1 ;;
      *)         setsid -f xdg-open "$target" >/dev/null 2>&1 ;;
    esac
    sleep 0.6; [[ -n $cls ]] && exec "$D/focus-app.sh" "$cls" ;;
esac
