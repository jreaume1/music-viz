#!/usr/bin/env bash
# volume.sh get <player> [host]        prints "<percent> <muted> <source>" (nothing if unknown)
#     muted: 0, 1, or 2 = playing, yet no sound comes out;  source: app | page | stream
# volume.sh set <player> <pct> [host]  sets the volume (0-100) and unmutes it
# volume.sh unmute <player>            unmutes the app's streams
# volume.sh align <player>             undoes a browser stream level that "set" left behind
# Uses the app's OWN volume: its MPRIS volume (Spotify, Elisa, VLC...), or for browsers the volume
# of the web page on [host], as reported by page-volume.user.js. Browsers always claim an MPRIS
# volume of 100%, so when no page reports, their PipeWire stream is the slider instead. That level
# would keep scaling every page afterwards, hence "align" once pages report their own volume.
name=${2%%.*}; [[ -n $name ]] || exit 1
RELAY=${MUSICVIZ_RELAY:-http://127.0.0.1:8974}
MARK=${XDG_CACHE_HOME:-$HOME/.cache}/music-viz/stream-level-$name
case $name in firefox|chrom*|brave*|librewolf|zen|google-chrome*|microsoft-edge*|vivaldi|opera|safari) browser=1 ;; *) browser=0 ;; esac
# the process behind the player: its streams are found by it too (Zen's are named after Zen, its player after Firefox)
pid=$(busctl --user status "org.mpris.MediaPlayer2.$2" 2>/dev/null | sed -n 's/^PID=\([0-9]*\)$/\1/p')
streams() {   # "<index> <percent> <muted> <corked>" per stream of this app, playing ones first
  pactl -f json list sink-inputs 2>/dev/null | python3 -Ic '
import json, sys
n, pid = sys.argv[1].lower(), sys.argv[2]; keys = ("application.name", "application.process.binary", "application.id", "node.name", "media.name")
hits = [i for i in json.load(sys.stdin) if any(n in str(i["properties"].get(k, "")).lower() for k in keys[:4])
        or str(i["properties"].get("media.name", "")).lower() == n or pid and str(i["properties"].get("application.process.id", "")) == pid]
for i in sorted(hits, key=lambda i: bool(i.get("corked"))):
    v = [c["value"] for c in i["volume"].values()]
    print(i["index"], round(max(v) * 100 / 65536) if v else 0, int(i["mute"]), int(bool(i.get("corked"))))' "$name" "$pid" 2>/dev/null
}
mpris_vol() { busctl --user get-property "org.mpris.MediaPlayer2.$1" /org/mpris/MediaPlayer2 \
  org.mpris.MediaPlayer2.Player Volume 2>/dev/null | awk '$1=="d"{printf "%d\n", $2*100+0.5}'; }
page() { [[ $2 =~ ^[A-Za-z0-9.-]*$ ]] && curl -fs --max-time 1 -H 'X-Music-Viz: 1' "$RELAY/$1?host=$2${3:+&pct=$3}" 2>/dev/null; }
case $1 in
  get)
    if ((browser)); then
      list=$(streams); src=page; out=$(page vol "$3")
      [[ -n $out ]] || { src=stream; out=$(awk 'NF {print $2, $3; exit}' <<<"$list"); }
      [[ $src == stream && $OSTYPE == darwin* ]] && exit      # (that can't be changed there)
      # Playing without any audible stream: tab muted, muted in the mixer... (no stream found at all: unknown, not muted)
      if [[ -n $list ]] && ! grep -qE '^[0-9]+ [0-9]+ 0 0$' <<<"$list" && [[ $(playerctl -p "$2" status 2>/dev/null) == Playing ]]; then
        read -r pct muted <<<"${out:-0 0}"; [[ $muted == 1 ]] || out="$pct 2"
      fi
      [[ -n $out ]] && echo "$out $src"
    else
      pct=$(mpris_vol "$2"); read -r _ level muted _ < <(streams)
      [[ $name == elisa && $pct == 99 ]] && pct=100   # Elisa reads its full volume back as 99%
      if [[ -n $pct ]]; then echo "$pct ${muted:-0} app"
      elif [[ -n $level && $OSTYPE != darwin* ]]; then echo "$level $muted stream"; fi
    fi ;;
  set)
    [[ $3 =~ ^[0-9]{1,3}$ ]] && (( 10#$3 <= 100 )) || exit 1
    pct=$((10#$3)) own=0
    if ((browser)); then
      if [[ $(page setvol "$4" "$pct") == ok ]]; then own=1
      else mkdir -p "${MARK%/*}"; : > "$MARK"; fi
    elif [[ -n $(mpris_vol "$2") ]]; then
      busctl --user set-property "org.mpris.MediaPlayer2.$2" /org/mpris/MediaPlayer2 \
        org.mpris.MediaPlayer2.Player Volume d "$(awk -v p=$pct 'BEGIN{printf "%.2f", p/100}')" 2>/dev/null && own=1
    fi
    streams | while read -r i _; do
      ((own)) || pactl set-sink-input-volume "$i" "$pct%"
      pactl set-sink-input-mute "$i" 0; done ;;
  unmute) streams | while read -r i _; do pactl set-sink-input-mute "$i" 0; done ;;
  align)
    [[ -e $MARK ]] || exit 0
    streams | while read -r i _; do pactl set-sink-input-volume "$i" 100%; done; rm -f "$MARK" ;;
esac
