#!/usr/bin/env bash
# Now-playing panel: spinning vinyl (album art label) + track info.
# Works with any MPRIS player: Spotify, browsers (SoundCloud/YouTube), VLC...
DIR=$(dirname "$(readlink -f "$0")"); shopt -s extglob
# the browser for the "Nothing playing" button: yours (browser.py), with its name, icon and player name
IFS=$'\t' read -r _ BNAME BICON BPLAYER < <(python3 -I "$DIR/browser.py" which 2>/dev/null)
BNAME=${BNAME:-Browser} BICON=${BICON:-$'\uf0ac'} BPLAYER=${BPLAYER%%.*}
CACHE=${XDG_CACHE_HOME:-$HOME/.cache}/music-viz; mkdir -p "$CACHE"
B=$'\e[1m'; R=$'\e[0m'
PAUSE_IDLE=5       # seconds paused before the panel falls back to the "Nothing playing" view
HINT_AFTER=5       # seconds the browser script or the Spotify extension has to be missing before the hint about it
TX=18 CTRL=8                                  # text column; row of the volume, controls and progress bar (see fit)
# no line wrapping: a row too long for the pane is cut off at its edge, instead of going on at the start of the next
# row, or on the last row scrolling the whole panel up (and leaving rows drawn before above the new ones)
# Ctrl+C, Ctrl+Z, Ctrl+\ and Ctrl+S in this half are plain keys: they can't stop or freeze the panel
stty -isig -ixon 2>/dev/null
# on the alternate screen: it keeps no history, so the wheel can't scroll the panel away (terminal tabs keep theirs)
printf '\e[?1049h\e[?25l\e[?7l\e[2J'; trap 'printf "\e[?25h\e[?7h\e[?1049l"; clear_img; clear_bar' EXIT
REC_ID=7001 BAR_ID=7002 SEEK_ID=7003                       # kitty image ids: the record and the volume bar (panel-mouse.py)
clear_img() { printf '\e_Ga=d,d=I,i=%d,q=2\e\\' $REC_ID; sent=""; }
wipe() {   # the pane empty, but for the record's picture: kitty keeps that (\e[2J would throw it away), to put it where it goes
  printf '\e[H\e[J\e_Ga=d,d=i,i=%d,q=2\e\\' $REC_ID; printf '\e_Ga=d,d=I,i=%d,q=2\e\\' $BAR_ID $SEEK_ID 7004 7005 7006
  rm -f "$RUN/hover-seek" "$RUN/hover-vol"; shown=__moved__; }
UNDER=-1073741825      # the record's layer: under text with a background (the time over the progress bar, panel-mouse.py)
sent="" sent_box="" REC_FIT=""      # the record kitty has (icat), and for which size; how to fit it in (see beside)
clear_bar() { printf '\e_Ga=d,d=I,i=%d,q=2\e\\' $BAR_ID; }
# The colors music-viz chose (MUSICVIZ_*). It writes them to $COLORS too, again when a theme is picked from the
# panel: then theme new takes them on
COLORS=$CACHE/colors
theme() {
  local k v
  [[ -n ${1-} ]] && while IFS='=' read -r k v; do [[ $k =~ ^MUSICVIZ_[A-Z]+$ ]] && printf -v "$k" '%s' "$v"; done < "$COLORS"
  [[ -n ${1-} ]] && export "${!MUSICVIZ_@}"      # for make-record.sh and the bars' pictures
  local a=${MUSICVIZ_ACCENT:-94;241;255}; UL=$'\e[4m\e[58:2::'${a//;/:}m      # an icon under the mouse: underlined in the accent color
  C=$'\e[38;2;'${MUSICVIZ_ACCENT:-94;241;255}m; M=$'\e[38;2;'${MUSICVIZ_MAIN:-255;94;241}m; D=$'\e[38;2;'${MUSICVIZ_DIM:-120;120;140}m
  OFF=$'\e[38;2;'${MUSICVIZ_OFF:-98;98;113}m      # buttons that can't be used now
  H=$'\e[38;2;'${MUSICVIZ_HINT:-189;94;255}m      # the hints about the browser script and the Spotify extension
  AL=$'\e[38;2;'${MUSICVIZ_ALBUM:-94;161;255}m PL=$'\e[38;2;'${MUSICVIZ_PLAYLIST:-138;107;255}m      # the album and playlist lines
  LABEL=${MUSICVIZ_LABEL:-#bd5eff-#5ef1ff}      # the label of a record without a cover (make-record.sh): one record per theme
  IDLE=$CACHE/idle; [[ $LABEL != "#bd5eff-#5ef1ff" ]] && IDLE=$CACHE/idle-${LABEL//[#]/}
  SEEKBAR=${MUSICVIZ_SEEKBAR:-$CACHE/seekbar}
  VOLBAR=${MUSICVIZ_VOLBAR:-$CACHE/volbar}
  if [[ ! -f $VOLBAR/100.png ]]; then      # (meanwhile, while it runs: the text bar)
    if [[ -n ${1-} ]]; then python3 "$DIR/make-volbar.py" "$VOLBAR" 2>/dev/null & else python3 "$DIR/make-volbar.py" "$VOLBAR" 2>/dev/null; fi
  fi; }
theme
# The music sources (sources.py): the buttons under "Nothing playing" (the sources setting), and the name, icon and brand
# color of the source line under a track. S_ALL: every source known, the ones in the menu first
declare -A S_NAME=() S_ICON=() S_COL=() S_ROW=() S_SITES=() S_PLAYERS=(); S_ALL=() S_MENU=()
load_sources() {   # (again when the settings preview others)
  local id nm ic col row sites players shown
  S_NAME=() S_ICON=() S_COL=() S_ROW=() S_SITES=() S_PLAYERS=() S_ALL=() S_MENU=()
while IFS=$'\x1f' read -r id nm ic col row sites players shown; do
  [[ -n $id ]] || continue
  S_ALL+=("$id"); S_NAME[$id]=$nm S_ICON[$id]=$ic S_COL[$id]=$col S_ROW[$id]=$row S_SITES[$id]=$sites S_PLAYERS[$id]=$players
  [[ $shown == 1 ]] && S_MENU+=("$id")
done < <(python3 -I "$DIR/sources.py" list "${MUSICVIZ_SOURCES-}" 2>/dev/null)
((${#S_ALL[@]})) || S_MENU=(spotify soundcloud youtube elisa browser)      # (sources.py missing: as before)
}
load_sources
brand() {   # REPLY: the color of source $1 (brand_colors = off, or none of its own: "")
  REPLY=""; [[ ${MUSICVIZ_BRAND:-on} != off && -n ${S_COL[$1]-} ]] && REPLY=$'\e[38;2;'${S_COL[$1]}m; return 0; }
source_of() {   # REPLY: the source that $1 (a page, or "") playing in player $2 (playerctl's name, up to the first dot) is
  local id h host=""; [[ $1 =~ ^https?://([A-Za-z0-9.-]+) ]] && host=${BASH_REMATCH[1],,}
  # the player first: the Spotify app gives its tracks as open.spotify.com pages, which are the web player's site
  for id in "${S_ALL[@]}"; do for h in ${S_PLAYERS[$id]}; do [[ $2 == "$h" ]] && { REPLY=$id; return 0; }; done; done
  if [[ -n $host ]]; then for id in "${S_ALL[@]}"; do for h in ${S_SITES[$id]}; do [[ $host == "$h" ]] && { REPLY=$id; return 0; }; done; done; fi
  REPLY=""; }
src_label() {   # REPLY: the icon and name on source $1's button
  local nm=${S_NAME[$1]-} ic=${S_ICON[$1]-}; [[ $1 == browser ]] && { nm=${nm:-$BNAME}; ic=${ic:-$BICON}; }
  REPLY="${ic:-$''} ${nm:-${1^}}"; }
wake() { [[ -n ${NAP-} ]] && echo >&"$NAP"; }      # ends a nap at once (bash would carry on with it after the trap)
redraw=1; trap 'show_ahead; redraw=1; wake' WINCH      # taken into fresh when a pass starts, so that a resize during one counts for the next
poke=0; trap 'poke=1; wake' USR1           # musicviz-url.sh: the view changed, the icons show it at once
nap() { read -r -t "$1" -u "$NAP" _; return 0; }      # waits like sleep, but a resize or a poke cuts it short
woken() { ((redraw || poke)); }
# mouse: panel-mouse.py drags the volume/progress bars and opens clicked links. It finds what is
# where from the rows saved in $RUN, and keeps us off a bar being dragged with $RUN/drag-<vol|seek>.
RUN=${XDG_RUNTIME_DIR:-/tmp}/music-viz-panel${MUSICVIZ_EXTRA:+-extra-$MUSICVIZ_EXTRA}; mkdir -p -m 700 "$RUN"; rm -f "$RUN"/*; declare -A saved      # (EXTRA: a player made in another window, with its own)
echo "$$" > "$RUN/pid"      # (see poke)
tty > "$RUN/tty"            # (see prepare)
mkfifo "$RUN/nap"; exec {NAP}<>"$RUN/nap"      # never written to: nap reads it
echo "$PPID" > "$RUN/kitty"      # for the close icon
touch "$RUN/colors-seen"      # $COLORS newer than this: a theme was picked
# panel-mouse.py draws on this terminal too: whatever takes more than one write (icat, long rows) holds this
# lock, or its drawing lands inside an escape sequence and the rest of that shows up as text
exec 9>"$RUN/tty.lock"
locked() { flock 9; "$@"; flock -u 9; }
mouse_pid=""
mouse_on() { [[ -n $mouse_pid ]] && kill -0 "$mouse_pid" 2>/dev/null && return
  python3 "$DIR/panel-mouse.py" "$RUN" "$TX" </dev/tty 2>>"$CACHE/mouse.log" 9>&- & mouse_pid=$!; }
save() { [[ ${saved[$1]-} == "$2" ]] || { saved[$1]=$2; printf '%s' "$2" > "$RUN/$1"; }; }
trap 'kill $mouse_pid $sk_pid 2>/dev/null; wait $mouse_pid 2>/dev/null; printf "\e[?1003l\e[?1002l\e[?1016l\e[?25h\e[?7h\e[?1049l"; clear_img; clear_bar; seek_on=1; clear_seek' EXIT
shown=""                                        # what image is currently placed

# OSC 8 hyperlink: clickable in kitty. $1=url $2=visible text
link() { if [[ -n $1 ]]; then printf '\e]8;;%s\e\\%s\e]8;;\e\\' "$1" "$2"; else printf '%s' "$2"; fi; }
urlenc() { local s=$1 o="" c i; for ((i = 0; i < ${#s}; i++)); do c=${s:i:1}
  case $c in [a-zA-Z0-9.~_-]) o+=$c ;; *) o+=$(printf '%%%02X' "'$c") ;; esac; done; printf '%s' "$o"; }
# Marquee: if text is wider than $2, slide back and forth through it (driven by $tick)
scroll() {
  local t=$1 w=$2 n=${#1} P=6 V=2 o s x off      # P: ticks it rests at each end, V: characters per tick
  ((n <= w)) && { printf '%s' "$t"; return; }
  o=$((n - w)); s=$(((o + V - 1) / V)); x=$((tick % (2 * s + 2 * P)))
  if ((x < P)); then off=0
  elif ((x < P + s)); then off=$(((x - P) * V))
  elif ((x < 2 * P + s)); then off=$o
  else off=$((o - (x - 2 * P - s) * V)); ((off < 0)) && off=0; fi
  printf '%s' "${t:off:w}"
}
LAST=$CACHE/last-player; last_p=""; [[ -f $LAST ]] && read -r last_p < "$LAST"      # survives restarts
rec_of=""; rec_since=0; rec_held=""; rec_sync=0; tick=0; last_title=""; est_key=""; est_ms=0; est_last=""; hold_key=""
fmt() { local s=${1%.*}; s=${s:-0}      # 3:47, from an hour on 2:37:47
  if ((s >= 3600)); then printf '%d:%02d:%02d' $((s/3600)) $((s/60%60)) $((s%60)); else printf '%d:%02d' $((s/60)) $((s%60)); fi; }
len_of() { local s=${1//$'\e]8;;'*([!$'\e'])$'\e\\'/}; s=${s//$'\e['*([0-9;])m/}; REPLY=${#s}; }   # without links and colors
mid() { len_of "$1"; local n=$(($2 - REPLY / 2 - $3)); printf -v REPLY '%*s%s' $((n > 0 ? n : 0)) "" "$1"; }   # centered on column $2, starting from column $3
row() {   # print a text row beside the record, centered (but the icon in row 1)
  local n=$1 s=$2
  if ((n > 1)); then n=$((TR + n - 2)); ((n < CTRL)) || return; mid "$s" $TC $TX; s=$REPLY; fi
  save "row$n" "$s"; lit "$s"; printf '\e[%d;%dH\e[K%s' "$n" "$TX" "$REPLY"; ((n == CTRL - 1)) && tip; return 0; }
NOUL=$'\e[24m\e[59m'
NARROW=$''      # icons no wider than a cell (in FiraCode Nerd Font): kitty draws them in one, not two
lit() {   # $1 with the link under the mouse underlined in its own color, as panel-mouse.py's lit() draws it
  # (an icon, one character with a space after it in the link or right after it, keeps its color: it's underlined in
  # the accent color, with that space as kitty draws it over both cells, unless it fits in one)
  local h="" open pre rest back=$'\e[39m' end=$'\e]8;;\e\\' in after g s1="" s3=""
  REPLY=$1; [[ -s $RUN/hover ]] || return 0; read -r h < "$RUN/hover"; [[ -n $h ]] || return 0
  open=$'\e]8;;'$h$'\e\\'; [[ $1 == *"$open"*"$end"* ]] || return 0
  pre=${1%%"$open"*}; rest=${1#*"$open"}; in=${rest%%"$end"*}; after=${rest#*"$end"}
  g=$in; [[ $g == " "* ]] && { s1=" "; g=${g:1}; }; [[ $g == *" " ]] && { s3=" "; g=${g%" "}; }      # (no regex: macOS's
  if ((${#g} == 1)) && [[ $g != " " && ( -n $s3 || $after == " "* ) ]]; then                       # isn't sure of icons)
    if [[ -n $s3 ]]; then
      if [[ $NARROW == *"$g"* ]]; then g=$UL$g$NOUL" "; else g=$UL$g" "$NOUL; fi
      REPLY=$pre$open$s1$g$end$after
    elif [[ $NARROW == *"$g"* ]]; then REPLY=$pre$open$UL$g$NOUL$end$after
    else REPLY=$pre$open$UL$g$end" "$NOUL${after:1}; fi
    return 0
  fi
  # text: underlined in its own color (59: the text's color, whatever an icon set before), the color left as it is
  REPLY=$pre$open$'\e[4m\e[59m'${rest%%"$end"*}$'\e[24m'$end${rest#*"$end"}; }
ctl() {   # $1 = buttons, level with the volume; $2 = time, progress bar and length, above them
  local c=$((BX + G / 2)) n; ((c > VX - 9)) && c=$((VX - 9))      # clear of the volume
  c=$((c - 3 * SB))      # (play stays in the middle)
  mid "$1" $c $CX; save "row$VOL" "$REPLY"; n=$REPLY; len_of "$n"; c=$((VX - CX - REPLY)); lit "$n"      # (the button under the mouse)
  locked printf '\e[%d;%dH%s%*s' "$VOL" "$CX" "$REPLY" $((c > 0 ? c : 0)) ""      # (up to the volume)
  [[ -e $RUN/drag-seek ]] && return
  save "row$CTRL" "$2"; locked printf '\e[%d;%dH\e[K%s' "$CTRL" "$CX" "$2"; }
tip() {   # the mouse on the progress bar: the time a click goes to, above it (panel-mouse.py), kept over that row's text
  local at c bg; ((seek_on)) && [[ -s $RUN/hover-seek ]] && read -r at c bg < "$RUN/hover-seek"
  [[ $at =~ ^[0-9:]+$ && $c =~ ^[0-9]+$ && $bg =~ ^[0-9]{1,3}\;[0-9]{1,3}\;[0-9]{1,3}$ ]] &&
    printf '\e[%d;%dH\e[48;2;%sm%s %s %s' $((CTRL - 1)) "$c" "$bg" "$C" "$at" "$R"; return 0; }
idle_ctl() { IDLE_CTL=""; ((SB)) && IDLE_CTL+="${C} $(link musicviz://spinback/ $'\uf0e2')    "; IDLE_CTL+="${D}"; IDLE_CTL+=" "$'\uf04a'"     "$'\uf04b'"     "$'\uf04e'" ${R}"; }      # the buttons, while there's nothing to control
barw() { bw=$((G - 6 - 2 * $1)); ((bw < 5)) && bw=5; SX=$((CX + $1 + 2)); }   # progress bar between the times, each $1 wide
fit() {   # fits everything to the pane: record and text, progress bar, volume and buttons (text without a row left is dropped)
  local h g gap=0 n; h=$(tput lines); cols=$(tput cols); ((h < 4)) && h=4; PANE_H=$h
  [[ -n ${AHEAD-} ]] && h=$AHEAD      # laid out for the height the pane is about to have (see prepare)
  BIG=$((cols >= 150 && h >= 18)); g=$((BIG ? 110 : 130))      # BIG: fullscreen, record above the text
  G=$((cols > g ? g : cols)); BX=$(((cols - G) / 2 + 1))      # the block it's all in, in the middle of a wide pane
  if ((BIG)); then gap=1; IMG_H=$((h - 11 > 16 ? 16 : h - 11))
  elif ((h >= 12)); then gap=1; IMG_H=$((h - 5 > 16 ? 16 : h - 5)); else IMG_H=$((h - 2 > 7 ? 7 : h - 2)); fi
  ((IMG_H > G / 6)) && IMG_H=$((G / 6 > 2 ? G / 6 : 2))
  IMG_W=$((IMG_H * 2)); n=$((IMG_H + 2 + 2 * gap))
  ROW=$((1 + gap + (h - gap - n) / 2)); CTRL=$((ROW + IMG_H + gap)); VOL=$((CTRL + 1 + gap))
  w=$((G - 2 * (IMG_W + GAP) - 2)); TR1=$((ROW + (IMG_H - 5) / 2)); ((TR1 < 2)) && TR1=2      # first of the 5 text rows
  TR0=$TR1      # the same without a record
  if ((BIG)); then
    ROW=$((2 + (h - 11 - IMG_H) / 2)); TR1=$((ROW + IMG_H + 1)); CTRL=$((TR1 + 6)); VOL=$((CTRL + 2)); w=$((G - 4))
    TR0=$((ROW + (CTRL - ROW - 4) / 2))
  fi
  ((w < 10)) && w=10
  CX=$((BX + 1)); SX=$CX; VX=$((BX + G / 2 + 13)); ((VX > BX + G - 17)) && VX=$((BX + G - 17))      # volume: right of the buttons
  SB=$((VX - CX >= 22))      # room for the spinback button
  if ((BIG)); then : > "$RUN/big"      # (see musicviz-url.sh)
  else rm -f "$RUN/big"; [[ -e $RUN/under ]] && { python3 -I "$DIR/pin.py" over >/dev/null 2>&1 9>&- & }; fi
  grep -qsx 'wmclass=pinned-music' "${XDG_CONFIG_HOME:-$HOME/.config}/kwinrulesrc" && PINNED=1 || PINNED=0      # a rule for the panel: pin.py's, or one made by hand
  idle_ctl; beside "$TW" force; }
GAP=4 TW=0      # cells between the record and the text; width of the text, 0 = no record
beside() {   # text ($1 wide) in the middle of the panel, record to the left of it (BIG: above it)
  [[ -e $RUN/drag-rec ]] && return      # record in hand: stays where it is
  local g y tr=${TR-} n=$1; if ((n)); then ((n < 24)) && n=24; ((n > w)) && n=$w; fi
  [[ $n == "$TW" && -z $2 ]] && return
  TW=$n
  TC=$((BX + G / 2))      # text in line with the buttons
  TR=$((TW ? TR1 : TR0))
  if ((TW && !BIG)); then TX=$((TC - TW / 2)); IMG_X=$((TX - 1 - GAP - IMG_W)); ((IMG_X < 0)) && { IMG_X=0; TX=$((IMG_W + GAP + 1)); }
  else IMG_X=$((BX - 1 + (G - IMG_W) / 2)); TX=$BX; fi
  g="$CTRL $IMG_W $IMG_H $IMG_X $ROW $TX $CX $VX $VOL"
  if [[ $g != "${saved[geom]-}" || $tr != "$TR" ]]; then rm -f "$RUN"/row*; saved=(); wipe      # (nothing left where things were)
    # the record moved to its new place at once (see place_), as icat fits it in: as high as its rows, unless that's too wide
    local px; px=$(kitten icat --print-window-size 2>/dev/null)
    if [[ $px =~ ^([0-9]+)x([0-9]+)$ ]] && ((IMG_W * BASH_REMATCH[1] * PANE_H < IMG_H * BASH_REMATCH[2] * cols)); then REC_FIT="c=$IMG_W"
    else REC_FIT="r=$IMG_H"; fi
  fi
  [[ $tr == "$TR" ]] || for ((y = ROW; y < CTRL; y++)); do printf '\e[%d;%dH\e[K' "$y" "$TX"; done      # the text moves
  save geom "$g"; icon_row; }
widest() {   # width of the longest of these lines, with their icons
  local s; REPLY=0; for s; do ((${#s} + 3 > REPLY)) && REPLY=$((${#s} + 3)); done; }

icon_row() {   # top right: view toggles, pop out / put back, settings, close while pinned. In the theme's main color,
               # the view shown alone in its accent color
  local i=() view c

  if [[ -n ${KITTY_LISTEN_ON-} ]]; then
    view=$(cat "$RUN/view" 2>/dev/null); [[ -n ${AHEAD-} ]] && view=$AHEAD_VIEW

    # Player-only: vinyl record
    c=$M
    [[ $view == player ]] && c=$C
    i+=("$c$(link musicviz://view/player $'\uf8d9')")

    # Visualizer-only: waveform
    c=$M
    [[ $view == visualizer ]] && c=$C
    i+=("$c$(link musicviz://view/visualizer $'\ue473')")
  fi

  if [[ -n ${MUSICVIZ_POP-} && -z ${MUSICVIZ_EXTRA-} ]]; then
    if [[ -e $RUN/popped ]]; then
      i+=("$M$(link musicviz://pop/toggle $'\uf08d')")
    else
      i+=("$M$(link musicviz://pop/toggle $'\uf08e')")
    fi
  fi

  if [[ -n ${MUSICVIZ_POP-} && -n ${MUSICVIZ_EXTRA-} ]]; then      # another player: what its button does (tabguard.py says)
    case $(cat "$RUN/popbtn" 2>/dev/null) in
      out) i+=("$M$(link musicviz://pop/player $'\uf08e')") ;;
      back) i+=("$M$(link musicviz://pop/player $'\uf08d')") ;;
    esac
  fi

  if [[ -n ${KITTY_LISTEN_ON-} ]]; then      # fullscreen, and out of it (tabguard.py says which)
    if [[ $(cat "$RUN/fs" 2>/dev/null) == 1 ]]; then i+=("$M$(link musicviz://pop/full $'\uf066')")
    else i+=("$M$(link musicviz://pop/full $'\uf065')"); fi
  fi

  [[ -n ${KITTY_LISTEN_ON-} ]] && i+=("$M$(link musicviz://term/new $'\uf120')")      # a terminal, in a new tab
  i+=("$M$(link musicviz://settings/panel $'\uf013')")
  [[ -n ${MUSICVIZ_POP-} && -z ${MUSICVIZ_EXTRA-} && ( ! -e $RUN/popped || $(cat "$RUN/fs" 2>/dev/null) == 1 ) ]] && ((PINNED)) &&      # (popped out: the title bar has one)
    i+=("$M$(link musicviz://pop/close $'\uf00d')")

  [[ -n ${MUSICVIZ_EXTRA-} ]] && i+=("$M$(link musicviz://pop/tab $'\uf00d')")      # that tab alone

  local n=${#i[@]} all
  printf -v all "%s   " "${i[@]}"
  all=${all%   }

  row 1 "$(printf '%*s' $((cols - TX + 1 - 4 * n)) '')${M}$all ${R}"      # (the space: the last one is drawn as wide too)
  return 0
}

# volume slot: 16 cells to the right of the transport buttons ("" clears it)
# $2 = volume whose picture goes over the bar, "" for none
volrow() { [[ -e $RUN/drag-vol ]] && return; save vol "$1"
  local pic; pic=$(clear_bar)
  [[ -n $2 ]] && pic=$'\e['$VOL';'$((VX + 2))$'H\e_Ga=T,f=100,t=f,i='$BAR_ID',p=1,c=9,r=1,C=1,q=2;'$(printf '%s' "$VOLBAR/$2.png" | base64 -w0)$'\e\\'
  local at=""; [[ -s $RUN/hover-vol ]] && read -r at < "$RUN/hover-vol"      # the mouse on it: the level a click sets (panel-mouse.py)
  [[ $at =~ ^[0-9]{1,3}%$ ]] && printf -v at '\e[%d;%dH%s%s%s%s%*s%s' "$VOL" $((VX + 12)) "$C" "$UL" "$at" "$NOUL" $((4 - ${#at})) "" "$R" || at=""
  locked printf '\e[%d;%dH%16s\e[%d;%dH%s%s%s' "$VOL" "$VX" "" "$VOL" "$VX" "$1" "$pic" "$at"; }
# progress bar picture (make-seekbar.py): draw_seek moves it on between the redraws of its row
seek_on=0; seek_p64=""; seek_d64=""; bar_hold=0; disp_key=""; disp_ms=0; disp_at=0
clear_seek() { ((seek_on)) && printf '\e_Ga=d,d=I,i=%d,q=2\e\\\e_Ga=d,d=I,i=7004,q=2\e\\\e_Ga=d,d=I,i=7005,q=2\e\\' $SEEK_ID; seek_on=0
  rm -f "$RUN/hover-seek"; }      # (7004: panel-mouse.py's light bar up to the mouse; 7005: the played part, over that)
draw_seek() {
  ((seek_on)) || return
  # being dragged: leave it alone, and afterwards wait for a fresh position
  [[ -e $RUN/drag-seek ]] && { bar_hold=1; return; }
  ((bar_hold)) && return
  local t=${EPOCHREALTIME/./} ms f W=$((bw * 10)); t=${t:0:-3}; ms=$disp_ms
  [[ $st == Playing ]] && ms=$((ms + t - disp_at))
  f=$((ms * W / (len / 1000))); ((f < 0)) && f=0; ((f > W)) && f=$W
  save seekpos "$disp_ms $disp_at $st $((len / 1000)) $bw"      # (panel-mouse.py draws the dot from it, as the mouse comes)
  printf '\e[%d;%dH\e_Ga=T,f=100,t=f,i=%d,p=1,x=%d,y=0,w=%d,h=20,c=%d,r=1,C=1,q=2;%s\e\\' \
    $CTRL $SX $SEEK_ID $((W - f)) $W $bw "$seek_b64"
  # the played part again, over panel-mouse.py's light bar up to the mouse: that shows only ahead of it. With the
  # mouse on the bar, with a dot where the song is
  local pic=$seek_p64; [[ -e $RUN/hover-seek && -n $seek_d64 ]] && pic=$seek_d64
  [[ -n $pic ]] && printf '\e_Ga=T,f=100,t=f,i=7005,p=1,x=%d,y=0,w=%d,h=20,c=%d,r=1,C=1,z=2,q=2;%s\e\\' \
    $((W - f)) $W $bw "$pic"
}
# the position shown: runs on its own, eased towards what the player says (some only report whole seconds)
track_seek() {   # $1 = position in ms, measured at $pos_at
  local want=$(($1)) got; [[ $st == Playing ]] && want=$((want + now - pos_at))
  got=$disp_ms; [[ $disp_st == Playing ]] && got=$((got + now - disp_at))
  if [[ $disp_key != "$p|$title" ]] || ((want - got > 1500 || got - want > 1500)); then got=$want
  elif [[ $st == Playing ]]; then got=$((got + (want - got) / 8)); fi
  disp_key="$p|$title"; disp_ms=$got; disp_at=$now; disp_st=$st
}
# YouTube in Firefox: a moment after a seek, its position (0 from then on) and length are gone. Until they're back, it's
# counted on from the last one known, and from the seeks the browser tells of (Seeked)
sk=""; sk_pid=""; sk_for=""; sk_ms=""; sk_at=0; kp_key=""; kp_ms=0; kp_at=0; kp_st=""
POS=${XDG_RUNTIME_DIR:-$CACHE}/music-viz-pos      # the same (and the length), for when the panel is started again
if [[ -f $POS ]]; then mapfile -t f < "$POS"
  if [[ "${f[2]} ${f[3]}" =~ ^[0-9]+\ [0-9]{13}$ ]] && ((${EPOCHREALTIME%[.,]*} - f[3] / 1000 < 600)); then
    kp_key=${f[0]} kp_ms=${f[2]} kp_at=${f[3]} kp_st=${f[4]}
    [[ ${f[1]} =~ ^[0-9]+$ ]] && { len_key=$kp_key; len_last=${f[1]}; }
  fi
fi
watch_seeks() {   # $1 = browser, "" for none
  [[ $1 == "$sk_for" ]] && return
  [[ -n $sk_pid ]] && { kill "$sk_pid" 2>/dev/null; exec {sk}<&-; }
  sk_pid=""; sk_for=$1; sk_ms=""
  [[ -n $1 ]] && command -v gdbus >/dev/null || return 0
  exec {sk}< <(exec gdbus monitor --session --dest "org.mpris.MediaPlayer2.$1" --object-path /org/mpris/MediaPlayer2 2>/dev/null 9>&-); sk_pid=$!; }
heard=""; re_status="'PlaybackStatus': <'([A-Za-z]+)'>"      # what the player says it does now
hear() {   # $1 = a line of it
  if [[ $1 =~ Seeked\ \(int64\ ([0-9]+) ]]; then sk_ms=$((BASH_REMATCH[1] / 1000)); sk_at=${EPOCHREALTIME/./}; sk_at=${sk_at:0:-3}
  elif [[ $1 =~ $re_status ]]; then heard=${BASH_REMATCH[1]}; fi; }
heard_seeks() {
  [[ -n $sk_pid ]] || return 0
  local l; while read -r -t 0.01 -u "$sk" l; do hear "$l"; done; return 0; }
listen() {   # waits 0.25 s, or until the player does something else than $st
  local l t rc end=$((${EPOCHREALTIME/[.,]/} + 250000))
  while t=$((end - ${EPOCHREALTIME/[.,]/})); ((t > 0)) && ! woken; do
    printf -v t '0.%06d' "$t"
    [[ -n $sk_pid ]] || { nap "$t"; return 0; }
    read -r -t "$t" -u "$sk" l; rc=$?
    if ((rc == 0)); then hear "$l"; [[ -n $heard && $heard != "$st" ]] && return 0
    elif ((rc <= 128)); then exec {sk}<&-; sk_pid=""; sk_for=""; fi      # gone: started again by watch_seeks
  done; return 0; }
keep_pos() {   # $1 = length the browser gave; changes pos (read at $pos_at) if it's gone
  local ms=0 f sp; [[ $pos =~ ^([0-9]+)([.]([0-9]+))?$ ]] && { f=${BASH_REMATCH[3]}000; ms=$((BASH_REMATCH[1] * 1000 + 10#${f:0:3})); }
  if [[ $1 =~ ^[1-9][0-9]*$ ]] || ((ms >= 1000)); then kp_key="$p|$title"; kp_ms=$ms; kp_at=$pos_at; kp_st=$st; sk_ms=""; return; fi
  [[ $kp_key == "$p|$title" ]] || return
  [[ $kp_st == Playing ]] && kp_ms=$((kp_ms + pos_at - kp_at)); kp_at=$pos_at; kp_st=$st
  if [[ -f $CACHE/seek-$p ]]; then read -r sp < "$CACHE/seek-$p"; rm -f "$CACHE/seek-$p"; [[ $sp =~ ^[0-9]+$ ]] && kp_ms=$((sp * 1000)); fi      # from this panel
  if [[ -n $sk_ms ]]; then kp_ms=$sk_ms; sk_ms=""; [[ $st == Playing ]] && kp_ms=$((kp_ms + pos_at - sk_at)); fi
  [[ $len =~ ^[0-9]+$ ]] && ((kp_ms > len / 1000)) && kp_ms=$((len / 1000))
  printf -v pos '%d.%03d' $((kp_ms / 1000)) $((kp_ms % 1000)); }
act_p="" act_title="" act_at=0 act_host=""      # what played last, when, and on which site (see the loop)
host_of() { REPLY=""; [[ $1 =~ ^https?://([A-Za-z0-9.-]+) ]] && REPLY=${BASH_REMATCH[1],,}; printf '%s' "$REPLY"; }
is_browser() { [[ ${1%%.*} =~ ^(firefox|chrom|brave|librewolf|zen|google-chrome|microsoft-edge|vivaldi|opera|safari|plasma-browser-integration) ]]; }
same_track() {   # $1 and $2 the same track, as a browser may tell it: "<title>", "<title> - YouTube", "Stream <title> by ..."
  [[ -n $1 && -n $2 ]] && [[ $1 == "$2" || $1 == *"$2"* || $2 == *"$1"* ]]; }
pick_player() {   # the one playing, else always the one that played last (if it's still open)
  local p s paused="" last=""
  # Plasma Browser Integration copies what a browser plays: the browser itself first (it has the volume, its name)
  for p in $(playerctl -l 2>/dev/null | grep -vx plasma-browser-integration) $(playerctl -l 2>/dev/null | grep -x plasma-browser-integration); do
    s=$(playerctl -p "$p" status 2>/dev/null)
    [[ $s == Playing ]] && { echo "$p"; return; }
    [[ $p == "$last_p" ]] && last=$p
    [[ $s == Paused && -z $paused ]] && paused=$p
  done
  [[ -n $last_p ]] && echo "$last" || echo "$paused"
}
# not `icat --clear`/auto-detect: those ask the terminal, and panel-mouse.py reads the replies
place() { locked place_ "$1"; }
# The record's gif turns while the music plays and stops where it is when that's paused
turn() {   # $1: put it at the angle it should have. (Where kitty is in a gif can't be asked, and it's a bit slow)
  [[ -n $rec_of && $shown == "$rec_of" && ! -e $RUN/drag-rec ]] || return 0
  local t=${EPOCHREALTIME/[.,]/} s=1 go="" c=""
  if [[ $st == Playing ]]; then s=3
    [[ -n $rec_held ]] && { rec_since=$((rec_since + t - rec_held)); rec_held=""; rec_sync=$t; }
    ((t - rec_sync > 3000000)) && go=1
  elif [[ -z $rec_held ]]; then rec_held=$t; fi
  if [[ -n $1$go ]]; then c=",c=$(((${rec_held:-$t} - rec_since) / 50000 % 36 + 1))"; rec_sync=$t
    ((s == 3)) && printf '\e_Ga=a,i=%d,s=1,q=2\e\\' $REC_ID; fi      # (so that the frame starts now)
  printf '\e_Ga=a,i=%d,s=%d%s,q=2\e\\' $REC_ID $s "$c"; }
place_() { # $1 = image file or "" to clear
  [[ -e $RUN/drag-rec ]] && { shown="__force__"; return; }      # record in hand (panel-mouse.py draws it)
  [[ $1 == "$shown" && ! -e $RUN/let-go ]] && return
  # the same record after a resize: still in kitty, so there at once, scaled to where it goes. Of another size now, it's
  # made again (next time round), and stays meanwhile: icat's takes its place, without a moment of nothing
  if [[ $shown == __moved__ && -n $1 && $1 == "$sent" && -n $REC_FIT && ! -e $RUN/let-go ]]; then
    printf '\e[%d;%dH\e_Ga=p,i=%d,p=1,%s,C=1,z=%d,q=2\e\\\e[1;1H' "$ROW" $((IMG_X + 1)) $REC_ID "$REC_FIT" $UNDER
    local v=""; [[ -f $RUN/view ]] && read -r v < "$RUN/view"      # (only the visualizer shown: not seen, so not made again)
    [[ $sent_box == "$IMG_W $IMG_H" || $v == visualizer ]] && shown=$1 || shown=__resize__
    return 0
  fi
  [[ $shown == __resize__ && $1 == "$sent" ]] || clear_img
  local y; for ((y = ROW; y < ROW + IMG_H; y++)); do printf '\e[%d;1H%*s' "$y" $((BIG ? cols : TX - 1)) ""; done    # stray text under it
  printf '\e[1;1H'      # (anything icat ends with lands at the top, so it can't scroll the panel)
  [[ -n $1 && -f $1 ]] && kitten icat --stdin=no --transfer-mode=file --image-id $REC_ID --z-index=$UNDER --align left --place ${IMG_W}x${IMG_H}@${IMG_X}x$((ROW - 1)) "$1" 2>/dev/null &&
    { sent=$1; sent_box="$IMG_W $IMG_H"; }
  printf '\e[?1003h\e[?1016h\e[?7l'      # icat may switch mouse reporting off (1003: moves too, for lit()), and wrapping on
  shown=$1
  local t=${EPOCHREALTIME/[.,]/} f=""
  [[ -f $RUN/let-go ]] && { read -r f < "$RUN/let-go"; rm -f "$RUN/let-go"; }      # the hand's angle (panel-mouse.py)
  [[ $1 == */spin.gif ]] || return 0
  [[ $1 == "$rec_of" ]] || { rec_of=$1; rec_since=$t; [[ -n $rec_held ]] && rec_held=$t; }
  [[ $f =~ ^[0-9]+$ ]] && { rec_since=$((t - f * 50000)); [[ -n $rec_held ]] && rec_held=$t; }
  turn 1
}
painted=0      # what the last pass drew, which repaint can draw again: 1 a track, 2 nothing playing (0: neither)
repaint() {   # resized: it all where it goes now, from what the last pass found (it looks again right after)
  case $painted in
    1) widest "$title" "$artist" "$album" "$pl_name" "$sdisp" "${hint_txt-}"; beside "$REPLY"
       place "$img"; volrow "$vol_line" "$vpic"; draw_info; time_bar again ;;
    2) idle_paint ;;
  esac; }
fresh_view() { printf '\e[?2026h'; wipe; fit; repaint; icon_row; printf '\e[?2026l'; }      # (kitty shows it all at once)
# A view switch changes this pane's height: kitty would show the old drawing cut off, its pictures moved, until the new
# one is made. So that's made first, for the height and view musicviz-url.sh says, into a file it prints right after
AHEAD="" AHEAD_VIEW="" FRAME_H=""
show_ahead() {   # the pane has the height it was made for: printed at once (here, so it never mixes with a redraw)
  [[ -n ${FRAME_H-} && -s $RUN/frame ]] || return 0
  local s; s=$(stty size </dev/tty 2>/dev/null)
  [[ ${s% *} == "$FRAME_H" ]] && { cat "$RUN/frame" >/dev/tty; FRAME_H=""; }
  return 0; }
prepare() {
  [[ -e $RUN/ahead && ! -e $RUN/ahead-done ]] || return 0
  read -r AHEAD AHEAD_VIEW < "$RUN/ahead"
  [[ $AHEAD =~ ^[0-9]+$ ]] && ((painted)) && { fresh_view > "$RUN/frame"; FRAME_H=$AHEAD; }
  AHEAD=""; : > "$RUN/ahead-done"; }
catchup() {   # resized while a pass asks the players: drawn now, not after it (which then draws in the new place)
  prepare
  ((redraw && painted)) || return 0
  redraw=0; fresh_view; }
secs() { REPLY=""; [[ -n $1 ]] && printf -v REPLY '%d.%06d' $(($1 / 1000000)) $(($1 % 1000000)); }

look() {   # the record to show for now: $img
  if [[ -f $rec/spin.gif ]]; then img=$rec/spin.gif
  elif [[ -f $IDLE/still.png ]]; then img=$IDLE/still.png      # being made: the empty one meanwhile
  else img=""; fi; }
# Last SoundCloud track, remembered across browser restarts (one field per line)
SC_LAST=$CACHE/sc-last; sc_saved=""
while :; do
  mouse_on
  if [[ $COLORS -nt $RUN/colors-seen ]]; then touch "$RUN/colors-seen"; theme new; load_sources; saved=(); redraw=1; fi      # all in the new colors
  ((fresh = redraw, redraw = 0, poke = 0))
  prepare
  # resized (a view shown alone, or both again), or a theme: laid out anew, and the track drawn there at once from what
  # this pass knew, in one go (kitty shows it all together), before it looks at the players again
  ((fresh)) && fresh_view
  icon_row
  p=$(pick_player)
  title=""; [[ -n $p ]] && title=$(playerctl -p "$p" metadata title 2>/dev/null)
  as_told=$title

  # What isn't playing stays only as long as it was playing a moment ago (Elisa's way: stopped, it says so and is gone):
  #  - stopped: the idle view at once
  #  - paused: the track that played last (act_*), for PAUSE_IDLE after it stopped playing, or after a button of the panel
  #    was used on it ($RUN/acted, musicviz-url.sh). Not counted again when a browser or Spotify changes the title
  #  - anything else: a browser's other tab, which its player shows once the tab that played is closed; another app that
  #    was paused all along. Those aren't playing, so the idle view at once (only when the panel starts: what's paused)
  if [[ -n $p && -n $title ]]; then
    pst=$(playerctl -p "$p" status 2>/dev/null)
    [[ -e $RUN/acted ]] && { rm -f "$RUN/acted"; act_p=$p act_title=$title act_at=$SECONDS; }
    if [[ ( -e $RUN/drag-rec && ! -s $RUN/empty ) || $pst == Playing ]]; then act_p=$p act_title=$title act_at=$SECONDS
    elif [[ $p == "$act_p" ]] && ((SECONDS - act_at < 3)) &&
         [[ $(host_of "$(playerctl -p "$p" metadata xesam:url 2>/dev/null)") == "$act_host" ]]; then :      # between two tracks
    elif [[ $pst != Paused ]]; then title=""
    elif [[ -z $act_p ]] && ((SECONDS < PAUSE_IDLE)); then act_p=$p act_title=$title act_at=$SECONDS      # (just started)
    elif [[ $p != "$act_p" ]] || { is_browser "$p" && ! same_track "$title" "$act_title"; }; then title=""
    elif ((SECONDS - act_at >= PAUSE_IDLE)); then title=""; fi
  fi
  if [[ -z $p || -z $title ]]; then
    save now ""; clear_seek; painted=0
    # idle: plain still record + friendly message + clickable list of open players
    idle=$IDLE
    if [[ ! -f $idle/still.png && ! -f $idle/.building ]]; then
      mkdir -p "$idle"; touch "$idle/.building"
      ( "$DIR/make-record.sh" "" "$idle" >/dev/null 2>&1; rm -f "$idle/.building" ) &
    fi
    lb() { printf '\e]8;;musicviz://launch/%s\e\\%s\e]8;;\e\\' "$1" "$2"; }   # launch buttons
    gap="    "
    # the sources setting's buttons (sources.py), in their brand colors: streaming ones in the first row, apps (and any
    # other open player) in the second, each column as wide as its widest button, so the two rows line up
    rs=() ra=() cw=()
    for id in "${S_MENU[@]}"; do [[ ${S_ROW[$id]-} == apps ]] && ra+=("$id") || rs+=("$id"); done
    for ((i = 0; i < ${#rs[@]} || i < ${#ra[@]}; i++)); do cw[i]=0
      for id in "${rs[i]-}" "${ra[i]-}"; do [[ -n $id ]] && src_label "$id" && ((${#REPLY} > cw[i])) && cw[i]=${#REPLY}; done
    done
    others=""      # open players no button stands for
    for q in $(playerctl -l 2>/dev/null); do
      n=${q%%.*}; [[ " $seen " == *" $n "* ]] && continue; seen+=" $n"
      [[ $n == "$BPLAYER" ]] && continue                 # the browser's button already is one
      [[ $n == plasma-browser-integration ]] && continue # (a copy of what a browser plays: that browser is listed)
      for id in "${S_MENU[@]}"; do [[ " ${S_PLAYERS[$id]-} " == *" $n "* ]] && continue 2; done      # has a button
      case $n in chromium) ic=$'\uf268' nm=Chromium ;; *) ic=$'\uf001' nm=$n ;; esac
      others+=$gap${C}$(link "musicviz://focus/$q" "$ic $nm")
    done; seen=""
    buttons_of() {   # $1 = the name of an array of sources; $2 = more after them (padded up to that)
      local -n ids=$1; local i out="" last=$((${#ids[@]} - 1)); REPLY=""
      for i in "${!ids[@]}"; do
        ((i)) && out+=$gap; brand "${ids[i]}"; out+=${REPLY:-$C}; src_label "${ids[i]}"
        out+=$(lb "${ids[i]}" "$REPLY"); ((i < last)) || [[ -n $2 ]] && printf -v out '%s%*s' "$out" $((cw[i] - ${#REPLY})) ""
      done
      REPLY=$out$2; }
    # (a source that's already open is switched to, see musicviz-url.sh)
    buttons_of rs ""; b3=""; [[ -n $REPLY ]] && b3="${D}"$'\uf144'"  $REPLY${R}"
    buttons_of ra "$others"; b4=""; [[ -n $REPLY ]] && b4="${D}"$'\uf2d0'"  ${REPLY#"$gap"}${R}"
    # as wide as each other, so they stay lined up
    len_of "$b3"; n3=$REPLY; len_of "$b4"; n4=$REPLY
    ((n3 < n4)) && printf -v b3 '%s%*s' "$b3" $((n4 - n3)) ""
    ((n4 < n3)) && printf -v b4 '%s%*s' "$b4" $((n3 - n4)) ""
    idle_paint() {   # (again by repaint: it all where it goes, after a resize)
    # the record stays, unless the buttons don't fit next to it
    len_of "$b3"; n=$REPLY; tw=$((n > w ? w : n)); x=$((BX + G / 2 - tw / 2)); ((x < IMG_W + GAP + 1)) && x=$((IMG_W + GAP + 1))
    if ((!BIG && x + n - 1 > cols)); then beside 0; place ""; save empty ""
    else
      beside "$n"; place "$( [[ -f $idle/still.png ]] && echo "$idle/still.png")"
      if [[ -f $idle/spin.gif && ! -d $idle/frames ]]; then mkdir -p "$idle/frames"; ( magick "$idle/spin.gif" -coalesce "$idle/frames/%02d.png" 2>/dev/null ) & fi
      save empty "$idle"      # it can be scratched (panel-mouse.py)
    fi
    row 2 "${M}${B}"$'\uf001'"  Nothing playing${R}"
    row 3 ""; row 4 "$b3"; row 5 "$b4"
    row 6 ""; volrow ""
    barw 4
    ctl "$IDLE_CTL" "${D}-:--  $(printf '─%.0s' $(seq 1 $bw))  -:--${R}"; }
    idle_paint; painted=2
    save last "$p"; st=""; heard=""; watch_seeks "$p"      # (Space goes on with it: panel-mouse.py, visualizer.py)
    for k in 1 2 3 4; do listen; [[ $heard == Playing ]] && break; woken && break; done
    continue
  fi

  save empty ""; catchup
  heard_seeks; heard=""
  st=$(playerctl -p "$p" status 2>/dev/null)
  [[ $st == Playing && $p != "$last_p" ]] && { last_p=$p; printf '%s\n' "$p" > "$LAST"; }
  artist=$(playerctl -p "$p" metadata artist 2>/dev/null)
  album=$(playerctl -p "$p" metadata album 2>/dev/null)
  art=$(playerctl -p "$p" metadata mpris:artUrl 2>/dev/null)
  # Elisa sends the cover itself as a data: URI (often far too long to pass to make-record.sh): save it as a file
  if [[ $art == data:*\;base64,* ]]; then
    dk=$CACHE/data/$(printf '%s' "$art" | md5sum | cut -c1-16)
    if [[ ! -s $dk ]]; then
      mkdir -p "$CACHE/data"
      if base64 -di <<<"${art#*,}" > "$dk.tmp" 2>/dev/null && [[ -s $dk.tmp ]]; then mv "$dk.tmp" "$dk"; else rm -f "$dk.tmp"; fi
    fi
    [[ -s $dk ]] && art="file://$dk" || art=""      # (if not, the file's embedded cover, below)
  fi
  url=$(playerctl -p "$p" metadata xesam:url 2>/dev/null)
  # Chromium-based browsers don't say which page plays, nor the artist: Plasma Browser Integration does, for the same
  # browser (kde:pid: its process). The page tells the site (and so the source, hints, the script's volume...)
  if [[ -z $url && $p =~ ^(chrom|brave|vivaldi|opera|google-chrome|microsoft-edge) ]]; then
    bpid=$(busctl --user status "org.mpris.MediaPlayer2.$p" 2>/dev/null | sed -n 's/^PID=\([0-9]*\)$/\1/p')
    if [[ -n $bpid ]] && [[ $(playerctl -p plasma-browser-integration metadata kde:pid 2>/dev/null) == "$bpid" ]]; then
      url=$(playerctl -p plasma-browser-integration metadata xesam:url 2>/dev/null)
      if [[ -z $artist ]]; then
        k_title=$(playerctl -p plasma-browser-integration metadata xesam:title 2>/dev/null)
        k_artist=$(playerctl -p plasma-browser-integration metadata xesam:artist 2>/dev/null)
        # "<title> by <artist>" from the browser: the page's own two (if they're the same song)
        [[ -n $k_artist && $title == "$k_title"* ]] && { title=$k_title; artist=$k_artist; }
      fi
      [[ -z $art ]] && art=$(playerctl -p plasma-browser-integration metadata mpris:artUrl 2>/dev/null)
    fi
  fi
  [[ $st == Playing ]] && act_host=$(host_of "$url")
  # browsers sometimes report the tab's page title instead of the track metadata:
  #   "Stream <title> by <artist> | Listen online for free on SoundCloud", "<title> - YouTube"
  if [[ $title =~ ^Stream\ (.+)\ by\ (.+)\ \|\ Listen\ online\ for\ free\ on\ SoundCloud$ ]]; then
    title=${BASH_REMATCH[1]}; [[ -z $artist ]] && artist=${BASH_REMATCH[2]}
  fi
  title=${title% | Listen online for free on SoundCloud}; title=${title% - YouTube}
  # local files (Elisa, VLC, ...): read tags + embedded cover with ffprobe/ffmpeg (cached per file)
  lpath=""
  if [[ $url == file://* ]]; then
    lpath=$(python3 -Ic 'import sys,urllib.parse;print(urllib.parse.unquote(sys.argv[1][7:]))' "$url")
    lk=$CACHE/local/$(printf '%s' "$lpath" | md5sum | cut -c1-16); mkdir -p "$CACHE/local"
    if [[ ! -f $lk.tags ]]; then
      ffprobe -v error -show_entries format_tags=title,artist,album,album_artist -of default=nw=1 "$lpath" 2>/dev/null |
        sed -nE 's/^TAG:(title|artist|album|album_artist)=/\1=/Ip' > "$lk.tags"
      ffmpeg -v error -y -i "$lpath" -an -c:v copy -frames:v 1 -f image2 "$lk.cover" 2>/dev/null || rm -f "$lk.cover"
      [[ -s $lk.cover ]] || rm -f "$lk.cover"
    fi
    t_title=$(sed -nE 's/^title=//Ip' "$lk.tags" | head -1); t_artist=$(sed -nE 's/^(artist|album_artist)=//Ip' "$lk.tags" | head -1)
    t_album=$(sed -nE 's/^album=//Ip' "$lk.tags" | head -1)
    base=${lpath##*/}; base=${base%.*}
    if [[ -n $t_title ]]; then title=$t_title
    elif [[ -z $t_artist && $base == *" - "* ]]; then t_artist=${base%% - *}; title=${base#* - }   # "Artist - Title"
    else title=$base; fi
    [[ -n $t_artist ]] && artist=$t_artist
    dir=${lpath%/*}
    if [[ -n $t_album ]]; then album=$t_album
    elif [[ $dir != "$HOME/Music" && $dir != "$HOME" ]]; then album=${dir##*/}; fi
    [[ -f $lk.cover && -z $art ]] && art="file://$lk.cover"
  fi
  # a site's own page title (e.g. SoundCloud ads on /discover) is not a song
  generic=0
  shopt -s nocasematch
  if [[ -z $artist && ( $title =~ (on|for\ free\ on)\ soundcloud$ || $title =~ ^(soundcloud|youtube)$ ) ]]; then
    generic=1; title="Advertisement"; [[ $url == *youtube* ]] && artist="Sponsored" || artist="Sponsored"
  fi
  shopt -u nocasematch
  # Firefox's own player often has no cover (SoundCloud): the same tab on another player
  # (Plasma Browser Integration) can have it
  if [[ -z $art && $url == http* ]] && ((!generic)); then
    for q in $(playerctl -l 2>/dev/null); do
      [[ $q != "$p" && $(playerctl -p "$q" metadata xesam:url 2>/dev/null) == "$url" ]] || continue
      art=$(playerctl -p "$q" metadata mpris:artUrl 2>/dev/null); [[ -n $art ]] && break
    done
  fi
  # covers in temporary files (browsers, Plasma Browser Integration) are deleted when the song changes:
  # keep a copy, named after what's in it
  if [[ $art == file://* && $art != "file://$CACHE/"* ]]; then
    ap=$(python3 -Ic 'import sys,urllib.parse;print(urllib.parse.unquote(sys.argv[1][7:]))' "$art")
    am=$(stat -c '%Y %s' "$ap" 2>/dev/null)
    if [[ -n $am && "$ap|$am" == "${tmp_art_of-}" ]]; then art=$tmp_art
    elif [[ -s $ap ]]; then
      mkdir -p "$CACHE/data"; dk=$CACHE/data/$(md5sum < "$ap" | cut -c1-16)
      [[ -s $dk ]] || { cp "$ap" "$dk.tmp" 2>/dev/null && mv "$dk.tmp" "$dk"; }
      if [[ -s $dk ]]; then art="file://$dk"; tmp_art_of="$ap|$am"; tmp_art=$art; fi
    fi
  fi
  len=$(playerctl -p "$p" metadata mpris:length 2>/dev/null)
  [[ -e $RUN/drag-seek ]] && bar_hold=1 || bar_hold=0
  pos=$(playerctl -p "$p" position 2>/dev/null)
  pos_at=${EPOCHREALTIME/./}; pos_at=${pos_at:0:-3}
  watch_seeks "$p"
  # Firefox doesn't always tell how far a YouTube video is, or how long: then music-viz.user.js can
  if [[ ! $len =~ ^[1-9][0-9]*$ && $url =~ ^https://((www|m|music)\.youtube\.com)/(watch\?(.*&)?v=|shorts/)([A-Za-z0-9_-]{11}) ]]; then
    vid=${BASH_REMATCH[5]}; yt_ms=""; yt_len=""; yt_id=""
    read -r yt_ms yt_len yt_id < <(curl -fs --max-time 0.5 -H 'X-Music-Viz: 1' "http://127.0.0.1:8974/at?host=${BASH_REMATCH[1]}"; echo)
    if [[ $yt_id == "$vid" && $yt_ms =~ ^[0-9]+$ && $yt_len =~ ^[1-9][0-9]*$ ]]; then
      len=$((yt_len * 1000)); printf -v pos '%d.%03d' $((yt_ms / 1000)) $((yt_ms % 1000)); pos_at=${EPOCHREALTIME/./}; pos_at=${pos_at:0:-3}; fi
  fi
  gave=$len
  # Firefox can briefly report no length (e.g. while a video loads): keep the last one for this track
  if [[ $len =~ ^[0-9]+$ ]] && ((len > 0)); then len_key="$p|$title"; len_last=$len
  elif [[ "$p|$title" == "${len_key-}" ]]; then len=$len_last; fi
  case ${p%%.*} in
    firefox|chrom*|brave*|librewolf|google-chrome*|microsoft-edge*|vivaldi|opera) heard_seeks; keep_pos "$gave"
      [[ $kp_key == "$p|$title" ]] && { [[ ${len_key-} == "$kp_key" ]] && l=$len_last || l=""; printf '%s\n' "$kp_key" "$l" "$kp_ms" "$kp_at" "$kp_st" > "$POS"; } ;;
  esac

  # --- text
  status_icon() { case $st in Playing) icon=$'';; Paused) icon=$'';; *) icon=$'';; esac; }
  status_icon
  src=${p%%.*}
  case "$url|$src" in
    file://*)             sicon=$'\uf1c7'; sname="${src^} · local file" ;;
    *soundcloud*)         sicon=$''; sname=SoundCloud ;;
    *youtube*|*youtu.be*) sicon=$''; sname=YouTube ;;
    *spotify*)            sicon=$''; sname=Spotify ;;
    *firefox*)            sicon=$''; sname=Firefox ;;
    *chrom*)              sicon=$''; sname=Chromium ;;
    *)                    sicon=$''; sname=$src ;;
  esac
  # shown as the source it is (sources.py): its name, icon and brand color ($sname stays what the rest goes by)
  source_of "$url" "$src"; sid=$REPLY; sdisp=$sname; scol=$C
  if [[ -n $sid ]]; then brand "$sid"; scol=${REPLY:-$C}
    if [[ $url != file://* ]]; then [[ -n ${S_NAME[$sid]} ]] && sdisp=${S_NAME[$sid]}; [[ -n ${S_ICON[$sid]} ]] && sicon=${S_ICON[$sid]}; fi
  fi
  # SoundCloud keeps reporting the song's details during ads; the userscript can see the ad
  if [[ $sname == SoundCloud ]] && ((!generic)) && [[ $(curl -fs --max-time 0.5 "http://127.0.0.1:8974/ad?ch=sc") == 1 ]]; then
    generic=1; title="Advertisement"; artist="Sponsored"; album=""; len=""; pos=""
  fi
  # ads can't be skipped or seeked (Spotify's are .../ad/<id> instead of .../track/<id>)
  ad=$generic
  [[ $sname == Spotify && "$url $(playerctl -p "$p" metadata mpris:trackid 2>/dev/null)" == *[/:]ad[/:]* ]] && ad=1
  catchup; pl_name=""; pl_url=""     # Spotify: the playlist it plays from, as told by the Spicetify extension
  if [[ $sname == Spotify ]] && ((!ad)); then
    { read -r pl_path; read -r pl_name; } < <(curl -fs --max-time 0.5 -H 'X-Music-Viz: 1' http://127.0.0.1:8974/playlist; echo)
    [[ -n $pl_name ]] && pl_url=https://open.spotify.com$pl_path
  fi
  # click targets
  case $sname in
    Spotify)
      tid=${url##*/track/}; tid=${tid%%\?*}
      # NOTE: spotify: URIs make the desktop app start playing whatever they point
      # at, so every link here is an https web page (opens in the browser, no playback)
      t_url=${tid:+https://open.spotify.com/track/$tid}; [[ -z $t_url ]] && t_url=$url
      # real artist/album IDs from the public track page (cached per track).
      a_url=""; l_url=""
      if [[ -n $tid ]]; then
        lf=$CACHE/links/$tid
        if [[ -s $lf ]]; then read -r aid lid < "$lf"
          a_url=${aid:+https://open.spotify.com/artist/$aid}; l_url=${lid:+https://open.spotify.com/album/$lid}
        elif [[ ! -e $lf.lock ]]; then
          mkdir -p "$CACHE/links"; touch "$lf.lock"
          ( html=$(curl -fsSL --max-time 10 -A 'Mozilla/5.0' "https://open.spotify.com/track/$tid")
            aid=$(grep -oE 'music:musician" content="https://open.spotify.com/artist/[A-Za-z0-9]+' <<<"$html" | head -1 | sed 's|.*/||')
            lid=$(grep -oE 'music:album" content="https://open.spotify.com/album/[A-Za-z0-9]+' <<<"$html" | head -1 | sed 's|.*/||')
            [[ -n $aid$lid ]] && echo "$aid $lid" > "$lf"; sleep 30; rm -f "$lf.lock" ) &
        fi
      fi ;;
    SoundCloud|YouTube)
      # open in the same browser that's playing
      ob() { printf 'musicviz://open/%s?url=%s' "$p" "$(urlenc "$1")"; }
      if [[ $sname == YouTube ]]; then
        vid=$(sed -nE 's#.*[?&]v=([A-Za-z0-9_-]{11}).*#\1#p; s#.*youtu\.be/([A-Za-z0-9_-]{11}).*#\1#p' <<<"$url" | head -1)
        page=${vid:+https://www.youtube.com/watch?v=$vid}; oe=https://www.youtube.com/oembed
        a_url=$(ob "https://www.youtube.com/results?search_query=$(urlenc "$artist")")
        l_url=$(ob "https://www.youtube.com/results?search_query=$(urlenc "$album $artist")")
      else
        page=${url%%\?*}; oe=https://soundcloud.com/oembed
        # keep just soundcloud.com/<user>/<track> (drop /comment-..., /sets/... extras)
        [[ $page =~ ^(https://soundcloud\.com/[^/]+/[^/]+) ]] && page=${BASH_REMATCH[1]}
        a_url=$(ob "https://soundcloud.com/search/people?q=$(urlenc "$artist")")
        l_url=$(ob "https://soundcloud.com/search/albums?q=$(urlenc "$album $artist")")
      fi
      # uploader's channel/profile via the site's public oEmbed (cached per video/track)
      # uploader's channel/profile (cached per video/track; see uploader.sh)
      lf=$CACHE/links/$(printf '%s|%s|%s|2' "$page" "$title" "$artist" | md5sum | cut -c1-16)      # (2: not the page's track if another plays)
      ((generic)) && lf=/dev/null/none
      sc_track=""; sc_au=""; sc_dur=""; sc_alb=""; sc_alb_url=""; sc_art=""; res=()
      if [[ -s $lf ]]; then
        mapfile -t res < "$lf"; au=${res[0]}; tu=${res[1]}; dur=${res[2]}
        [[ ${res[6]} == https://* ]] && sc_art=${res[6]}
        [[ $dur =~ ^[0-9]+$ ]] && sc_dur=$dur
        [[ $au == https://* ]] && { a_url=$(ob "$au"); sc_au=$au; }
        [[ $tu == https://* && $tu != "$page" ]] && sc_track=$tu
        if [[ -n ${res[3]} && ${res[4]} == https://soundcloud.com/* ]]; then   # album / EP it's on
          sc_alb=${res[3]}; sc_alb_url=${res[4]}; typ=${res[5]^^}; [[ $typ == ALBUM ]] && typ=Album
          [[ ${sc_alb^^} != *"${typ^^}"* ]] && sc_alb="$sc_alb · $typ"
        fi
      fi
      # (asked again for what was saved before the cover was: "v2" after its 7 lines)
      if ((!generic)) && [[ ${res[7]-} != v2 && ! -e $lf.lock ]]; then
        mkdir -p "$CACHE/links"; touch "$lf.lock"
        ( out=$("$DIR/uploader.sh" "$sname" "$page" "$title" "$artist")
          if [[ $out == https://* || $out == *$'\n'https://* ]]; then
            mapfile -t r <<<"$out"; r+=("" "" "" "" "" "" ""); printf '%s\n' "${r[@]:0:7}" v2 > "$lf"; fi
          sleep 30; rm -f "$lf.lock" ) &
      fi
      t_url=$url ;;
    *) t_url=$url; a_url=""; l_url="" ;;
  esac

  # --- vinyl: build once per cover art (in background), spin while playing
  # no cover from the player: the site's own (YouTube's thumbnail, SoundCloud's artwork from uploader.sh)
  if [[ -z $art ]] && ((!generic)); then
    if [[ $sname == YouTube && -n $vid ]]; then art=https://i.ytimg.com/vi/$vid/mqdefault.jpg      # (16:9 without bars)
    elif [[ $sname == SoundCloud ]]; then art=$sc_art; fi
  fi
  ((generic)) && art=""      # ads: not the song's cover
  key=$(printf '%s' "${art:-$title $LABEL}" | md5sum | cut -c1-16); rec=$CACHE/$key
  if [[ ! -f $rec/spin.gif && ! -f $rec/.building ]]; then
    mkdir -p "$rec"; touch "$rec/.building"
    ( "$DIR/make-record.sh" "$art" "$rec" >/dev/null 2>&1; rm -f "$rec/.building" ) &
  fi
  look
  ((fresh || TW == 0)) && { widest "$title" "$artist" "$album"; beside "$REPLY"; }      # (again below, with all the lines)
  place "$img"; turn
  ((generic)) && { a_url=""; l_url=""; sc_track=""; sc_alb=""; }   # ads: nothing to link to
  if [[ -n $lpath ]]; then   # local file: album/folder line shows the file in Dolphin
    a_url=""; l_url="musicviz://reveal/$p?path=$(urlenc "$lpath")"
  fi
  focus_url="musicviz://focus/$p?hint=$(urlenc "$title")"
  # browser audio (YouTube/SoundCloud/...): title jumps to the playing tab instead of a new one
  [[ $sname != Spotify ]] && t_url=$focus_url
  # SoundCloud playing from a feed (/discover, /stream): song name opens the track's own page
  [[ $sname == SoundCloud && -n $sc_track ]] && t_url=$(ob "$sc_track")
  # SoundCloud: title/artist navigate the PLAYING tab in-app (userscript), so music keeps going.
  # Falls back to the links above if the userscript isn't installed.
  if [[ $sname == SoundCloud ]] && ((!generic)); then
    sn() { printf 'musicviz://scnav/%s?cmd=%s&url=%s&hint=%s' "$p" "$1" "$(urlenc "$2")" "$(urlenc "$title")"; }
    t_url=$(sn track "$sc_track"); a_url=$(sn artist "$sc_au")
    # prefer the looked-up album: the name SoundCloud reports may have no page of its own
    if [[ -n $sc_alb ]]; then
      album=$sc_alb
      l_url=$(printf 'musicviz://scnav/%s?cmd=%s&url=%s&hint=%s' "$p" "$(urlenc "go:${sc_alb_url#https://soundcloud.com}")" "$(urlenc "$sc_alb_url")" "$(urlenc "$title")")
    fi
  fi
  # SoundCloud, YouTube: the playlist it plays from, as told by music-viz.user.js (YouTube: else by the address)
  if [[ $sname == SoundCloud || $sname == YouTube ]] && ((!generic)); then
    host=""; [[ $url =~ ^https?://([A-Za-z0-9.-]+) ]] && host=${BASH_REMATCH[1]}
    { read -r pl_src; read -r pl_name; } < <(curl -fs --max-time 0.5 -H 'X-Music-Viz: 1' "http://127.0.0.1:8974/from?host=$host"; echo)
    [[ $sname == YouTube && -z $pl_src && $url =~ [?\&]list=([A-Za-z0-9_-]{2,64}) ]] && pl_src=${BASH_REMATCH[1]}
    pl_page=""; pl_else=Playlist
    if [[ $sname == YouTube && $pl_src =~ ^[A-Za-z0-9_-]{2,64}$ ]]; then
      pl_page=https://www.youtube.com/playlist?list=$pl_src
      [[ $host == music.youtube.com ]] && pl_page=https://music.youtube.com/playlist?list=$pl_src
      pl_url=$(ob "$pl_page")
      case $pl_src in
        WL) pl_name="Watch later" ;;  LL) pl_name="Liked videos" ;;  LM) pl_name="Liked music" ;;
        RDCLAK*) ;;
        RD*) pl_name=${pl_name:-Mix}; pl_url=$focus_url ;;     # endless, without a page of its own: go to the tab
      esac
    elif [[ $sname == SoundCloud && $pl_src == /*/sets/* && https://soundcloud.com$pl_src != "$sc_alb_url" ]]; then   # (albums have their line)
      pl_page=https://soundcloud.com$pl_src; pl_url=$(sn "$(urlenc "go:$pl_src")" "$pl_page")
      pl_else=${pl_src#*/sets/}; pl_else=${pl_else%%/*}; pl_else=${pl_else//-/ }
      [[ $pl_src == /discover/* ]] && pl_else="SoundCloud playlist"
    fi
    if [[ -z $pl_page ]]; then pl_name=""
    elif [[ -z $pl_name ]]; then
      [[ $sname == SoundCloud ]] && plf=set || plf=pl; pl_type=""
      plf=$CACHE/links/$plf-$(printf '%s' "$pl_page" | md5sum | cut -c1-16)
      if [[ -s $plf ]]; then { read -r pl_name; read -r pl_type; } < "$plf"
      elif ((EPOCHSECONDS - $(stat -c %Y "$plf.try" 2>/dev/null || echo 0) > 600)); then      # ask every 10 minutes at most
        mkdir -p "$CACHE/links"; touch "$plf.try"
        ( out=$("$DIR/uploader.sh" "${sname}List" "$pl_page"); if [[ -n $out ]]; then printf '%s\n' "$out" > "$plf"; else touch "$plf.no"; fi ) &
      fi
      if [[ -n $pl_name && -n $pl_type ]]; then      # an album / EP: goes on the album line
        typ=${pl_type^^}; [[ $typ == ALBUM ]] && typ=Album
        album=$pl_name; [[ ${album^^} != *"${typ^^}"* ]] && album+=" · $typ"
        l_url=$pl_url; sc_alb_url=$pl_page; pl_name=""
      elif [[ $sname != SoundCloud || -s $plf || -e $plf.no ]] || ((EPOCHSECONDS - $(stat -c %Y "$plf.try" 2>/dev/null || echo 0) > 12)); then
        pl_name=${pl_name:-$pl_else}      # (SoundCloud: no line until it's known which of the two it is)
      fi
    fi
  fi
  if [[ $sname == SoundCloud && $st == Playing ]] && ((!generic)); then   # remember it (the SoundCloud button opens its page, musicviz-url.sh)
    sc_now=$(printf '%s\n' "$title" "$artist" "$album" "$sc_track" "$sc_au" "$sc_alb_url" "$rec" "$sc_dur")
    if [[ $sc_now != "$sc_saved" ]]; then
      printf '%s\n' "$sc_now" > "$SC_LAST.tmp" && mv "$SC_LAST.tmp" "$SC_LAST"; sc_saved=$sc_now; fi
  fi
  [[ $t_url == file://* ]] && t_url=""
  # title/artist/album: long text ping-pongs side to side (see scroll())
  widest "$title" "$artist" "$album" "$pl_name" "$sdisp" "${hint_txt-}"; n=$TX; beside "$REPLY"      # (the hint: as last time)
  ((n == TX)) || place "$img"
  draw_info() {   # 2 title, 3 artist, 4 album, then the playlist (if any) and the source; $CTRL volume + controls
    local none="${D}"$'\u2014'"${R}" n=5
    row 2 "${M}${B}$(link "$t_url" "${icon}  $(scroll "$title" $((w-3)))")${R}"
    if [[ -n $artist ]]; then row 3 "${C}$(link "$a_url" $'\uf007'"  $(scroll "$artist" $((w-3)))")${R}"
    else row 3 "${C}"$'\uf007'"  ${none}"; fi
    if [[ -n $album ]]; then row 4 "${AL}$(link "$l_url" $'\uf51f'"  $(scroll "$album" $((w-3)))")${R}"
    elif [[ $sname == YouTube ]]; then n=4      # hardly ever has one: no line for it
    else row 4 "${AL}"$'\uf51f'"  ${none}"; fi
    if [[ -n $pl_name ]]; then   # playlist above the source
      row $((n++)) "${PL}$(link "$pl_url" $'\uf03a'"  $(scroll "$pl_name" $((w-3)))")${R}"
    fi
    if [[ -n $hint ]] && ((n >= 6)); then row $((n++)) "$src_line   ${H}$(link "$help" $'\uf05a')${R}"      # no room: just its icon
    else row $((n++)) "$src_line"; [[ -n $hint ]] && row $((n++)) "$hint"; fi
    for ((; n < 7; n++)); do row $n ""; done
  }
  [[ $title != "$last_title" ]] && { tick=0; last_title=$title; }
  src_line="${scol}$(link "$focus_url" "${sicon}  ${sdisp}")${R}"      # (in its brand color)
  # volume slider: the playing app's own volume, click, drag or scroll it
  catchup; site=""; [[ $url =~ ^https?://([A-Za-z0-9.-]+) ]] && site=${BASH_REMATCH[1]}
  vol_line=""; vpic=""; vol=""; muted=""; vsrc=""; read -r vol muted vsrc < <("$DIR/volume.sh" get "$p" "$site")
  # 2 = playing without sound (tab muted...): believe it once it lasts, it also happens while loading
  [[ "$p|$site" == "${vol_key-}" ]] || { vol_key="$p|$site"; quiet=0; vol_ok=$vol; }
  if [[ $muted == 2 ]]; then ((++quiet < 3)) && { vol=$vol_ok; muted=0; } || muted=1
  else quiet=0; vol_ok=$vol; fi
  # a browser stream level set from here before its pages reported: undo it while nothing plays
  [[ $vsrc == page && $st != Playing && -e $CACHE/stream-level-${p%%.*} ]] && "$DIR/volume.sh" align "$p"
  if [[ -n $vol ]]; then
    [[ $muted == 1 ]] && vcur=0 || vcur=$vol      # level shown, and where scrolling starts from (panel-mouse.py)
    vn=8; vfill=$(((vcur * vn + 50) / 100)); ((vfill > vn)) && vfill=$vn; vbar=$M
    vpic=$vcur; ((vpic > 100)) && vpic=100; [[ -f $VOLBAR/$vpic.png ]] || vpic=""   # no pictures: text bar
    for ((i = 0; i <= vn; i++)); do
      ((i == vfill + 1)) && vbar+=$D
      ((i < vfill)) && ch='━' || ch='─'
      ((i == vfill)) && ch='●'
      [[ -n $vpic ]] && ch=' '
      vbar+=$(link "musicviz://vol/$p?pct=$((i * 100 / vn))&site=$site&cur=$vcur" "$ch")
    done
    [[ $muted == 1 ]] && vtxt=mute || vtxt="$vol%"
    # icon 1 + gap 1 + bar 9 + gap 1 + text 4 = 16 cells, centred under the record
    vol_line="${C}"$'\uf028'" ${vbar}${R} ${C}${vtxt}${R}"      # (the theme's color, like the play controls)
  else      # no volume to change (a browser without the page script): full, greyed out like the buttons, no links
    vol_line="${OFF}"$'\uf028 \u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u25cf 100%'"${R}"
    # YouTube or SoundCloud: a click says why, and how to change that (the page about the browser script)
    [[ $site =~ (^|\.)(youtube\.com|soundcloud\.com)$ ]] &&
      vol_line="$(link "musicviz://help/$p" "${OFF}"$'\uf028 \u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u25cf 100%')${R}"
  fi
  # hints = off: never) a hint while YouTube or SoundCloud plays in a browser without the script (help-browser.html), or
  # Spotify without the Spicetify extension (help-spotify.html). Counted in the width of the text (above, from the next
  # time round) so it lines up with the rest, like a long title
  hint=""; hint_txt=""; need=""
  if [[ ${MUSICVIZ_HINTS:-on} != off ]]; then
    if [[ $site =~ (^|\.)(youtube\.com|soundcloud\.com)$ ]]; then
      case ${p%%.*} in firefox|chrom*|brave*|librewolf|zen|google-chrome*|microsoft-edge*|vivaldi|opera|safari)
        if [[ $vsrc != page ]] || [[ $site == *soundcloud.com && $(curl -fs --max-time 0.3 "http://127.0.0.1:8974/alive?ch=sc") != 1 ]]; then
          need="Violentmonkey"; [[ $p == safari* ]] && need=Userscripts      # (Safari takes Userscripts)
          what="browser script"; help="musicviz://help/$p"
        fi ;;
      esac
    elif [[ $p == spotify* && $(curl -fs --max-time 0.3 "http://127.0.0.1:8974/alive") != 1 ]]; then      # (it asks all the time)
      need=Spicetify; what="Spotify extension"; help="musicviz://help/$p?page=spotify"
    fi
  fi
  # only once it has been missing a while: just after a (re)start, the script hasn't found the panel again yet
  if [[ -z $need ]]; then need_since=""; elif [[ -z ${need_since-} || $need != "$need_was" ]]; then need_since=$SECONDS need_was=$need; fi
  if [[ -n $need ]] && ((SECONDS - need_since >= HINT_AFTER)); then
    hint_txt="Add $need + $what ›"      # (widest adds the icon)
    hint="${H}$(link "$help" $'\uf05a'"  Add $need + $what ›")${R}"      # (all of it in the hints' color, hint_color)
  fi
  volrow "$vol_line" "$vpic"
  draw_info; catchup
  # SoundCloud doesn't report progress to the browser. The browser script (2.1) reads it off SoundCloud's player
  # bar; without it: the track's duration, and elapsed time counted here (pauses with the player, resets per
  # track, follows seeks made from this panel via $CACHE/seek-<player>, but not what's done in the page itself)
  now=$EPOCHREALTIME; now=${now/./}; now=${now:0:-3}            # ms
  pos_ms=0; [[ $pos =~ ^([0-9]+)([.]([0-9]+))?$ ]] && { pf=${BASH_REMATCH[3]}000; pos_ms=$((BASH_REMATCH[1] * 1000 + 10#${pf:0:3})); }
  # (Firefox now and then passes on a length for SoundCloud, never a position that means anything: whatever
  # it said, the page's own time comes first; without it, the count, unless Firefox is telling right now)
  sc_ms="" sc_d=${sc_dur:-$((${len:-0} / 1000000))}
  if [[ $sname == SoundCloud ]] && ((!generic)); then
    read -r sc_ms sc_len sc_id < <(curl -fs --max-time 0.5 -H 'X-Music-Viz: 1' "http://127.0.0.1:8974/at?host=soundcloud.com"; echo)
    [[ $sc_ms =~ ^[0-9]+$ && $sc_len =~ ^[1-9][0-9]*$ && $sc_id == /* ]] || sc_ms=""
  fi
  if [[ -n $sc_ms ]]; then
    est_key="$title|$artist"; est_ms=$sc_ms      # (should the script stop answering, the count goes on from here)
    rm -f "$CACHE/seek-$p"
    len=$((sc_len * 1000)); pos=$((sc_ms / 1000)); pos_at=$now; pos_ms=$sc_ms
  elif [[ -z $gave || $gave == 0 ]] && [[ $sname == SoundCloud ]] && ((sc_d > 0 && !generic)); then
    [[ "$title|$artist" != "$est_key" ]] && { est_key="$title|$artist"; est_ms=0; }
    [[ $st == Playing && -n $est_last ]] && est_ms=$((est_ms + now - est_last))
    if [[ -f $CACHE/seek-$p ]]; then read -r sp < "$CACHE/seek-$p"; rm -f "$CACHE/seek-$p"
      [[ $sp =~ ^[0-9]+$ ]] && est_ms=$((sp * 1000)); fi
    ((est_ms > sc_d * 1000)) && est_ms=$((sc_d * 1000))
    len=$((sc_d * 1000000)); pos=$((est_ms / 1000)); pos_at=$now; pos_ms=$est_ms
  elif [[ -n $pos ]]; then
    # Firefox can keep advancing Position while Paused, so ignore clock-like drift then. A real
    # seek shows up as a jump. hold_known=0: only ever seen paused, so a drifting time is bogus.
    hp=${pos%.*}; hk="$p|$title|$url"
    if [[ $st == Playing ]]; then hold_pos=$hp; hold_known=1; hold_st=Playing
      [[ -f $CACHE/seek-$p ]] && rm -f "$CACHE/seek-$p"
    elif [[ $hk != "$hold_key" ]]; then hold_pos=$hp; hold_known=0; hold_st=$st
      [[ -n $len ]] && ((hp > 0 && hp >= len / 1000000)) && hold_pos=""
    else
      hd=$((hp - hold_raw))
      if [[ $hold_st == Playing ]] || ((hd < 0 || hd > (now - hold_at) / 1000 + 2)); then
        hold_pos=$hp; hold_known=1
      elif ((hd > 0 && !hold_known)); then hold_pos=""; fi
      hold_st=$st
    fi
    if [[ $st != Playing && -f $CACHE/seek-$p ]]; then read -r sp < "$CACHE/seek-$p"; rm -f "$CACHE/seek-$p"
      [[ $sp =~ ^[0-9]+$ ]] && { hold_pos=$sp; hold_known=1; }; fi
    [[ $hp != "$hold_pos" ]] && pos_ms=$((${hold_pos:-0} * 1000))
    hold_key=$hk; hold_raw=$hp; hold_at=$now; pos=$hold_pos
  fi
  est_last=$now
  # for the turntable (scratch.py); the record's frames are cut out of its gif once
  secs "$rec_since"; since=$REPLY; secs "$rec_held"
  save now "$p"$'\n'"$st"$'\n'"${pos:-}"$'\n'"$lpath"$'\n'"$title"$'\n'"$rec"$'\n'"$since"$'\n'"$REPLY"
  if [[ -f $rec/spin.gif && ! -d $rec/frames ]]; then
    mkdir -p "$rec/frames"; ( magick "$rec/spin.gif" -coalesce "$rec/frames/%02d.png" 2>/dev/null ) &
  fi
  # transport buttons + clickable (seekable) progress bar
  O=$'\e]8;;' E=$'\e\\' X=$'\e]8;;\e\\'
  catchup
  # what the player allows right now (MPRIS): unavailable buttons are dimmed and not clickable
  read -r _ can_prev _ can_next _ can_seek _ can_pause _ can_play <<<"$(busctl --user get-property \
    "org.mpris.MediaPlayer2.$p" /org/mpris/MediaPlayer2 org.mpris.MediaPlayer2.Player \
    CanGoPrevious CanGoNext CanSeek CanPause CanPlay 2>/dev/null | tr '\n' ' ')"
  ((ad)) && { can_prev=false; can_next=false; can_seek=false; }
  btn() { # $1=cmd $2=icon $3=enabled(true/false)
    if [[ $3 == false ]]; then printf '%s %s %s' "$OFF" "$2" "$C"
    else printf '%s %s %s' "${O}musicviz://ctl/$p?cmd=$1${E}" "$2" "${X}"; fi; }
  buttons() {
    local pp=$'\uf04b' ok=${can_play:-true} sb=""; [[ $st == Playing ]] && pp=$'\uf04c' ok=${can_pause:-true}
    if ((SB)); then      # thrown back to the start by panel-mouse.py
      if [[ $can_seek == false || -z $len || $len -le 0 ]]; then sb="$OFF "$'\uf0e2'" $C   "
      else sb="${O}musicviz://spinback/$p${E} "$'\uf0e2'" ${X}   "; fi
    fi
    controls="${C}$sb$(btn previous $'\uf04a' "${can_prev:-true}")   $(btn play-pause "$pp" "$ok")   $(btn next $'\uf04e' "${can_next:-true}")${R}"; }
  buttons
  time_bar() {   # the time, progress bar and length, with the buttons under them ($1 = again: drawn again, as it was)
  if [[ -n $len && $len -gt 0 && ( -n $pos || -n $hold_key ) ]]; then
    lens=$((len / 1000000)); poss=${pos%.*}; poss=${poss:-0}
    [[ -n $pos ]] && t=$(fmt "$poss") || t="-:--"
    tl=$(fmt "$lens"); tw=$((${#t} > ${#tl} ? ${#t} : ${#tl})); printf -v t '%*s' "$tw" "$t"
    barw "$tw"
    fill=$((poss * bw / lens)); ((fill > bw)) && fill=$bw
    if [[ ! -f $SEEKBAR/$bw-dot.png ]]; then python3 "$DIR/make-seekbar.py" "$bw" "$SEEKBAR" 2>/dev/null; fi      # (-dot: 1.5)
    if [[ -f $SEEKBAR/$bw.png ]]; then
      seek_on=1; seek_b64=$(printf '%s' "$SEEKBAR/$bw.png" | base64 -w0); [[ ${1-} == again ]] || track_seek "$pos_ms"
      seek_p64="" seek_d64=""; [[ -f $SEEKBAR/$bw-played.png ]] && seek_p64=$(printf '%s' "$SEEKBAR/$bw-played.png" | base64 -w0)
      [[ -f $SEEKBAR/$bw-dot.png ]] && seek_d64=$(printf '%s' "$SEEKBAR/$bw-dot.png" | base64 -w0)
    else clear_seek; fi
    bar="$M"
    for ((i = 0; i < bw; i++)); do
      ((i == fill)) && bar+="$D"
      ((i < fill)) && ch='━' || ch='─'
      ((seek_on)) && ch=' '
      if [[ $can_seek == false ]]; then bar+="$ch"
      else bar+="${O}musicviz://seek/$p?pos=$(( (2 * i + 1) * lens / (2 * bw) ))&len=$lens${E}${ch}${X}"; fi
    done
    time_row="${D}${t}${R}  ${bar}${R}  ${D}${tl}${R}"; ctl "$controls" "$time_row"; draw_seek
  elif ((ad)); then clear_seek; time_row=""; ctl "$controls" ""
  else   # no length known yet: keep the bar visible, just not clickable
    clear_seek
    barw 4
    time_row="${D}-:--  $(printf '─%.0s' $(seq 1 $bw))  -:--${R}"; ctl "$controls" "$time_row"
  fi; }
  time_bar; painted=1
  for k in 1 2 3 4; do
    listen; tick=$((tick + 1)); woken && break
    [[ -n $heard ]] || heard=$(playerctl -p "$p" status 2>/dev/null)
    if [[ -n $heard && $heard != "$st" ]]; then      # paused, or going on: shown at once, the rest follows
      now=${EPOCHREALTIME/./}; now=${now:0:-3}
      [[ $disp_st == Playing ]] && disp_ms=$((disp_ms + now - disp_at)); disp_at=$now; disp_st=$heard; st=$heard
      turn; status_icon; buttons; ctl "$controls" "$time_row"; draw_seek; draw_info; break
    fi
    [[ $(playerctl -p "$p" metadata title 2>/dev/null) == "$as_told" ]] || break      # another track: right away
    look; place "$img"
    ((k < 4)) && { draw_info; draw_seek; }
  done
done
