#!/usr/bin/env bash
# The panel's settings button (the gear at its top right, musicviz://settings/). Opens the settings screen
# (settings.py) in a tab of the panel's own window; saved, the panel can restart so the changes count.
#   settings.sh           from the button: opens that tab (without remote control: the settings file in your editor)
#   settings.sh --in-tab  what runs in the tab
D=$(dirname "$(readlink -f "$0")")
confdir=${XDG_CONFIG_HOME:-$HOME/.config}/music-viz; conf=$confdir/config
run=${XDG_RUNTIME_DIR:-/tmp}/music-viz-panel

if [[ ${1-} != --in-tab ]]; then
  if [[ -n ${KITTY_LISTEN_ON-} ]]; then
    # already open (the gear clicked again): back to that tab, not another one
    kitten @ --to "$KITTY_LISTEN_ON" focus-tab --match 'title:^music-viz\ssettings$' >/dev/null 2>&1 && exit 0
    kitten @ --to "$KITTY_LISTEN_ON" launch --type=tab --tab-title "music-viz settings" \
      "$D/settings.sh" --in-tab >/dev/null 2>&1 && exit 0
  fi
  python3 -I "$D/settings.py" --ensure
  if [[ $OSTYPE == darwin* ]]; then exec open -t "$conf"; else exec xdg-open "$conf"; fi
fi

python3 -I "$D/settings.py"; code=$?
case $code in
  10) ;;                  # saved: restart (below)
  12) ;;                  # edit the file by hand (below)
  *) exit 0 ;;            # saved without a restart, or nothing to save
esac
if ((code == 12)); then
python3 -I "$D/settings.py" --ensure
editor=${VISUAL:-${EDITOR:-}}
if [[ -z $editor ]]; then for e in nano micro vim vi; do command -v "$e" >/dev/null && { editor=$e; break; }; done; fi
before=$(cksum < "$conf")
while :; do
  $editor "$conf"
  [[ $(cksum < "$conf") == "$before" ]] && exit 0      # nothing changed: back to the panel
  # what music-viz would say about it at its next start (--themes reads the config too)
  problems=$(bash "${MUSICVIZ_LAUNCHER:-music-viz}" --themes 2>&1 >/dev/null)
  clear
  if [[ -n $problems ]]; then
    printf '%s\n\nThese settings are left at their defaults. e: edit again, r: restart anyway, anything else: later\n' "$problems"
  else printf 'Saved. Restart the panel now so the changes count? [Y/n] '; fi
  read -rn1 k; echo
  [[ -n $problems && $k == [eE] ]] && continue
  [[ -n $problems && $k != [rR] ]] && exit 0
  [[ -z $problems && $k == [nN] ]] && exit 0
  break
done
fi

# restart: close this panel, wait until it and its launcher have ended (they take the relay with them), start it again
kitty=$(cat "$run/kitty" 2>/dev/null); launcher=$(ps -o ppid= -p "$kitty" 2>/dev/null | tr -d ' ')
again=${MUSICVIZ_RESTART:-music-viz}
[[ $kitty =~ ^[0-9]+$ ]] || { echo "Couldn't find the panel: restart it yourself."; read -rn1; exit 1; }
# started by a systemd service of yours (one with a unit file: not an app launched from the menu): it restarts it
unit=$(sed -n 's#.*/\([^/]*\.service\)$#\1#p' "/proc/$launcher/cgroup" 2>/dev/null | head -1)
if [[ -n $unit && -n $(systemctl --user show -p FragmentPath --value "$unit" 2>/dev/null) ]]; then
  setsid -f systemctl --user restart "$unit" </dev/null >/dev/null 2>&1; exit 0
fi
python3 -Ic 'import os, sys
if os.fork(): sys.exit()
os.setsid(); os.execvp("bash", ["bash", "-c", sys.argv[1], "_"] + sys.argv[2:])' '
  kill "$1"; while kill -0 "$1" 2>/dev/null || { [[ -n $2 ]] && kill -0 "$2" 2>/dev/null; }; do sleep 0.2; done
  sleep 0.5; unset KITTY_LISTEN_ON KITTY_WINDOW_ID KITTY_PID; MUSICVIZ_DETACHED=1 exec "$3"' "$kitty" "$launcher" "$again" </dev/null \
  >>"${XDG_CACHE_HOME:-$HOME/.cache}/music-viz/panel.log" 2>&1
