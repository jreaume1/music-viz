#!/usr/bin/env bash
# Now-playing panel: spinning vinyl (album art label) + track info.
# Works with any MPRIS player: Spotify, browsers (SoundCloud/YouTube), VLC...
DIR=$(dirname "$(readlink -f "$0")"); shopt -s extglob
CACHE=${XDG_CACHE_HOME:-$HOME/.cache}/music-viz; mkdir -p "$CACHE"
C=$'\e[38;2;'${MUSICVIZ_ACCENT:-94;241;255}m; M=$'\e[38;2;'${MUSICVIZ_MAIN:-255;94;241}m; D=$'\e[38;2;'${MUSICVIZ_DIM:-120;120;140}m
B=$'\e[1m'; R=$'\e[0m'
PAUSE_IDLE=15      # seconds paused before the panel falls back to the "Nothing playing" view
TX=18 CTRL=8                                  # text column; row of the volume, controls and progress bar (see fit)
printf '\e[?25l\e[2J'; trap 'printf "\e[?25h"; clear_img; clear_bar' EXIT
REC_ID=7001 BAR_ID=7002 SEEK_ID=7003                       # kitty image ids: the record and the volume bar (panel-mouse.py)
clear_img() { printf '\e_Ga=d,d=I,i=%d,q=2\e\\' $REC_ID; }
clear_bar() { printf '\e_Ga=d,d=I,i=%d,q=2\e\\' $BAR_ID; }
SEEKBAR=${MUSICVIZ_SEEKBAR:-$CACHE/seekbar}
VOLBAR=${MUSICVIZ_VOLBAR:-$CACHE/volbar}; [[ -f $VOLBAR/100.png ]] || python3 "$DIR/make-volbar.py" "$VOLBAR" 2>/dev/null
redraw=1; trap 'redraw=1' WINCH
# mouse: panel-mouse.py drags the volume/progress bars and opens clicked links. It finds what is
# where from the rows saved in $RUN, and keeps us off a bar being dragged with $RUN/drag-<vol|seek>.
RUN=${XDG_RUNTIME_DIR:-/tmp}/music-viz-panel; mkdir -p -m 700 "$RUN"; rm -f "$RUN"/*; declare -A saved
echo "$PPID" > "$RUN/kitty"      # for the close icon
# panel-mouse.py draws on this terminal too: whatever takes more than one write (icat, long rows) holds this
# lock, or its drawing lands inside an escape sequence and the rest of that shows up as text
exec 9>"$RUN/tty.lock"
locked() { flock 9; "$@"; flock -u 9; }
mouse_pid=""
mouse_on() { [[ -n $mouse_pid ]] && kill -0 "$mouse_pid" 2>/dev/null && return
  python3 "$DIR/panel-mouse.py" "$RUN" "$TX" </dev/tty 2>>"$CACHE/mouse.log" 9>&- & mouse_pid=$!; }
save() { [[ ${saved[$1]-} == "$2" ]] || { saved[$1]=$2; printf '%s' "$2" > "$RUN/$1"; }; }
trap 'kill $mouse_pid 2>/dev/null; wait $mouse_pid 2>/dev/null; printf "\e[?1002l\e[?1016l\e[?25h"; clear_img; clear_bar; seek_on=1; clear_seek' EXIT
shown=""                                        # what image is currently placed

# OSC 8 hyperlink: clickable in kitty. $1=url $2=visible text
link() { if [[ -n $1 ]]; then printf '\e]8;;%s\e\\%s\e]8;;\e\\' "$1" "$2"; else printf '%s' "$2"; fi; }
urlenc() { local s=$1 o="" c i; for ((i = 0; i < ${#s}; i++)); do c=${s:i:1}
  case $c in [a-zA-Z0-9.~_-]) o+=$c ;; *) o+=$(printf '%%%02X' "'$c") ;; esac; done; printf '%s' "$o"; }
# Marquee: if text is wider than $2, slide back and forth through it (driven by $tick)
scroll() {
  local t=$1 w=$2 n=${#1} P=6 o x off
  ((n <= w)) && { printf '%s' "$t"; return; }
  o=$((n - w)); x=$((tick % (2 * o + 2 * P)))
  if ((x < P)); then off=0
  elif ((x < P + o)); then off=$((x - P))
  elif ((x < 2 * P + o)); then off=$o
  else off=$((o - (x - 2 * P - o))); fi
  printf '%s' "${t:off:w}"
}
LAST=$CACHE/last-player; last_p=""; [[ -f $LAST ]] && read -r last_p < "$LAST"      # survives restarts
rec_since=0; tick=0; last_title=""; paused_key=""; paused_since=0; est_key=""; est_ms=0; est_last=""; hold_key=""
fmt() { local s=${1%.*}; s=${s:-0}; printf '%d:%02d' $((s/60)) $((s%60)); }
len_of() { local s=${1//$'\e]8;;'*([!$'\e'])$'\e\\'/}; s=${s//$'\e['*([0-9;])m/}; REPLY=${#s}; }   # without links and colors
mid() { len_of "$1"; local n=$(($2 - REPLY / 2 - $3)); printf -v REPLY '%*s%s' $((n > 0 ? n : 0)) "" "$1"; }   # centered on column $2, starting from column $3
row() {   # print a text row beside the record, centered (but the icon in row 1)
  local n=$1 s=$2
  if ((n > 1)); then n=$((TR + n - 2)); ((n < CTRL)) || return; mid "$s" $TC $TX; s=$REPLY; fi
  save "row$n" "$s"; printf '\e[%d;%dH\e[K%s' "$n" "$TX" "$s"; }
ctl() {   # $1 = buttons, level with the volume; $2 = time, progress bar and length, above them
  local c=$((BX + G / 2)) n; ((c > VX - 9)) && c=$((VX - 9))      # clear of the volume
  mid "$1" $c $CX; save "row$VOL" "$REPLY"; n=$REPLY; len_of "$n"; REPLY=$((VX - CX - REPLY))
  locked printf '\e[%d;%dH%s%*s' "$VOL" "$CX" "$n" $((REPLY > 0 ? REPLY : 0)) ""      # (up to the volume)
  [[ -e $RUN/drag-seek ]] && return
  save "row$CTRL" "$2"; locked printf '\e[%d;%dH\e[K%s' "$CTRL" "$CX" "$2"; }
barw() { bw=$((G - 6 - 2 * $1)); ((bw < 5)) && bw=5; SX=$((CX + $1 + 2)); }   # progress bar between the times, each $1 wide
fit() {   # fits everything to the pane: record and text, progress bar, volume and buttons (text without a row left is dropped)
  local h g gap=0 n; h=$(tput lines); cols=$(tput cols); ((h < 4)) && h=4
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
  if ((BIG)); then : > "$RUN/big"      # (see musicviz-url.sh)
  else rm -f "$RUN/big"; [[ -e $RUN/under ]] && { python3 -I "$DIR/pin.py" over >/dev/null 2>&1 9>&- & }; fi
  grep -qs '^\[music-viz\]' "${XDG_CONFIG_HOME:-$HOME/.config}/kwinrulesrc" && PINNED=1 || PINNED=0      # by pin.py
  beside "$TW" force; }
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
  [[ $g == "${saved[geom]-}" && $tr == "$TR" ]] || { rm -f "$RUN"/row*; saved=(); shown="__force__"; }
  [[ $tr == "$TR" ]] || for ((y = ROW; y < CTRL; y++)); do printf '\e[%d;%dH\e[K' "$y" "$TX"; done      # the text moves
  save geom "$g"; icon_row; }
widest() {   # width of the longest of these lines, with their icons
  local s; REPLY=0; for s; do ((${#s} + 3 > REPLY)) && REPLY=$((${#s} + 3)); done; }
icon_row() {   # top right: pop out / put back (pin.py), and close while it's pinned
  [[ -n ${MUSICVIZ_POP-} ]] || return 0
  if [[ -e $RUN/popped ]]; then row 1 "$(printf '%*s' $((cols - TX - 3)) '')${D}$(link musicviz://pop/toggle $'\uf08d')${R}"
  elif ((!PINNED)); then row 1 "$(printf '%*s' $((cols - TX - 3)) '')${D}$(link musicviz://pop/toggle $'\uf08e')${R}"
  else row 1 "$(printf '%*s' $((cols - TX - 7)) '')${D}$(link musicviz://pop/toggle $'\uf08e')   $(link musicviz://pop/close $'\uf00d')${R}"; fi; }
# volume slot: 16 cells to the right of the transport buttons ("" clears it)
# $2 = volume whose picture goes over the bar, "" for none
volrow() { [[ -e $RUN/drag-vol ]] && return; save vol "$1"
  local pic; pic=$(clear_bar)
  [[ -n $2 ]] && pic=$'\e['$VOL';'$((VX + 2))$'H\e_Ga=T,f=100,t=f,i='$BAR_ID',p=1,c=9,r=1,C=1,q=2;'$(printf '%s' "$VOLBAR/$2.png" | base64 -w0)$'\e\\'
  locked printf '\e[%d;%dH%16s\e[%d;%dH%s%s' "$VOL" "$VX" "" "$VOL" "$VX" "$1" "$pic"; }
# progress bar picture (make-seekbar.py): draw_seek moves it on between the redraws of its row
seek_on=0; bar_hold=0; disp_key=""; disp_ms=0; disp_at=0
clear_seek() { ((seek_on)) && printf '\e_Ga=d,d=I,i=%d,q=2\e\\' $SEEK_ID; seek_on=0; }
draw_seek() {
  ((seek_on)) || return
  # being dragged: leave it alone, and afterwards wait for a fresh position
  [[ -e $RUN/drag-seek ]] && { bar_hold=1; return; }
  ((bar_hold)) && return
  local t=${EPOCHREALTIME/./} ms f W=$((bw * 10)); t=${t:0:-3}; ms=$disp_ms
  [[ $st == Playing ]] && ms=$((ms + t - disp_at))
  f=$((ms * W / (len / 1000))); ((f < 0)) && f=0; ((f > W)) && f=$W
  printf '\e[%d;%dH\e_Ga=T,f=100,t=f,i=%d,p=1,x=%d,y=0,w=%d,h=20,c=%d,r=1,C=1,q=2;%s\e\\' \
    $CTRL $SX $SEEK_ID $((W - f)) $W $bw "$seek_b64"
}
# the position shown: runs on its own, eased towards what the player says (some only report whole seconds)
track_seek() {   # $1 = position in ms, measured at $pos_at
  local want=$(($1)) got; [[ $st == Playing ]] && want=$((want + now - pos_at))
  got=$disp_ms; [[ $disp_st == Playing ]] && got=$((got + now - disp_at))
  if [[ $disp_key != "$p|$title" ]] || ((want - got > 1500 || got - want > 1500)); then got=$want
  elif [[ $st == Playing ]]; then got=$((got + (want - got) / 8)); fi
  disp_key="$p|$title"; disp_ms=$got; disp_at=$now; disp_st=$st
}
pick_player() {   # the one playing, else always the one that played last (if it's still open)
  local p s paused="" last=""
  for p in $(playerctl -l 2>/dev/null); do
    s=$(playerctl -p "$p" status 2>/dev/null)
    [[ $s == Playing ]] && { echo "$p"; return; }
    [[ $p == "$last_p" ]] && last=$p
    [[ $s == Paused && -z $paused ]] && paused=$p
  done
  [[ -n $last_p ]] && echo "$last" || echo "$paused"
}
# not `icat --clear`/auto-detect: those ask the terminal, and panel-mouse.py reads the replies
place() { locked place_ "$1"; }
place_() { # $1 = image file or "" to clear
  [[ -e $RUN/drag-rec ]] && { shown="__force__"; return; }      # record in hand (panel-mouse.py draws it)
  [[ $1 == "$shown" && $redraw == 0 ]] && return
  clear_img
  local y; for ((y = ROW; y < ROW + IMG_H; y++)); do printf '\e[%d;1H%*s' "$y" $((BIG ? cols : TX - 1)) ""; done    # stray text under it
  [[ -n $1 && -f $1 ]] && kitten icat --stdin=no --transfer-mode=file --image-id $REC_ID --align left --place ${IMG_W}x${IMG_H}@${IMG_X}x$((ROW - 1)) "$1" 2>/dev/null
  printf '\e[?1002h\e[?1016h'      # icat may switch mouse reporting off
  shown=$1; rec_since=$EPOCHREALTIME
}

# Last SoundCloud track, remembered across browser restarts (one field per line)
SC_LAST=$CACHE/sc-last SC_LOAD=$CACHE/sc-load; sc_saved=""
sc_last_view() {   # after the SoundCloud button is clicked: show the last track, paused
  [[ -f $SC_LOAD && -s $SC_LAST ]] || return 1
  # keep showing while Firefox is up (20 s grace for it to start)
  if (( EPOCHSECONDS - $(stat -c %Y "$SC_LOAD") > 20 )) && ! pgrep -x firefox >/dev/null; then
    rm -f "$SC_LOAD"; return 1; fi
  local f t a al tu au alu r d bw k
  mapfile -t f < "$SC_LAST"
  t=${f[0]} a=${f[1]} al=${f[2]} tu=${f[3]} au=${f[4]} alu=${f[5]} r=${f[6]} d=${f[7]}
  widest "$t" "$a" "$al" "SoundCloud · last played" "12345678901234567890"; beside "$REPLY"
  place "$( [[ -f $r/still.png ]] && echo "$r/still.png")"; redraw=0
  nav() { [[ -n $2 ]] && printf 'musicviz://scnav/firefox?cmd=%s&url=%s&hint=soundcloud' "$(urlenc "$1")" "$(urlenc "$2")"; }
  for k in 1 2 3 4; do
    row 2 "${M}${B}$(link "$(nav track "$tu")" $''"  $(scroll "$t" $((w-3)))")${R}"
    if [[ -n $a ]]; then row 3 "${C}$(link "$(nav artist "$au")" $''"  $(scroll "$a" $((w-3)))")${R}"
    else row 3 "${D}"$''"  "$'—'"${R}"; fi
    if [[ -n $al ]]; then row 4 "${D}$(link "$(nav "go:${alu#https://soundcloud.com}" "$alu")" $''"  $(scroll "$al" $((w-3)))")${R}"
    else row 4 "${D}"$''"  "$'—'"${R}"; fi
    sleep 0.25; tick=$((tick + 1))
  done
  row 5 "${D}$(link "musicviz://focus/firefox?hint=soundcloud" $''"  SoundCloud · last played")${R}"
  row 6 "${D}"$''"  ${C}$(link musicviz://launch/spotify $''" Spotify")    $(link musicviz://launch/youtube $''" YouTube")${R}"
  volrow ""
  local total="-:--"; [[ $d =~ ^[0-9]+$ ]] && total=$(fmt "$d")
  barw ${#total}
  ctl "${D} "$'\uf04a'"     "$'\uf04b'"     "$'\uf04e'" ${R}" "${D}$(printf '%*s' ${#total} 0:00)  $(printf '─%.0s' $(seq 1 $bw))  ${total}${R}"
}

while :; do
  mouse_on
  if ((redraw)); then printf '\e[2J'; shown="__force__"; fit; fi
  icon_row
  p=$(pick_player)
  title=""; [[ -n $p ]] && title=$(playerctl -p "$p" metadata title 2>/dev/null)

  # paused (or stopped) for longer than PAUSE_IDLE -> show the idle view instead
  if [[ -n $p && -n $title ]]; then
    if [[ -e $RUN/drag-rec || $(playerctl -p "$p" status 2>/dev/null) == Playing ]]; then paused_key=""
    elif [[ $paused_key != "$p|$title" ]]; then paused_key="$p|$title"; paused_since=$SECONDS
    elif ((SECONDS - paused_since >= PAUSE_IDLE)); then title=""; fi
  fi
  if [[ -z $p || -z $title ]]; then
    save now ""; clear_seek
    sc_last_view && continue
    # idle: friendly message + clickable list of open players, no record
    beside 0; place ""; redraw=0
    lb() { printf '\e]8;;musicviz://launch/%s\e\\%s\e]8;;\e\\' "$1" "$2"; }   # launch buttons
    gap="    "
    # bottom row: Elisa under Spotify, Firefox under SoundCloud (padded to their 9 / 12 cells),
    # then any other open player
    apps="$(lb elisa $'\uf001'" Elisa")  ${gap}$(lb firefox $'\uf269'" Firefox")   "
    for q in $(playerctl -l 2>/dev/null); do
      n=${q%%.*}; [[ " $seen " == *" $n "* ]] && continue; seen+=" $n"
      case $n in spotify|firefox|elisa) continue ;;      # these already have a button
                 chromium) ic=$'\uf268' nm=Chromium ;; *) ic=$'\uf001' nm=$n ;; esac
      apps+=$gap$(link "musicviz://focus/$q" "$ic $nm")
    done; seen=""
    # Firefox only registers with MPRIS once something plays, so ask the SoundCloud
    # userscript directly whether a SoundCloud tab is open
    sc_open=0; [[ $(curl -fs --max-time 0.5 "http://127.0.0.1:8974/alive?ch=sc") == 1 ]] && sc_open=1
    row 2 "${M}${B}"$'\uf001'"  Nothing playing${R}"
    # SoundCloud always sits in the middle; if its tab is already open, jump to it instead
    if ((sc_open)); then sc_btn=$(link "musicviz://focus/firefox?hint=soundcloud" $'\uf1be'" SoundCloud")
    else sc_btn=$(lb soundcloud $'\uf1be'" SoundCloud"); fi
    b3="${D}"$'\uf144'"  ${C}$(lb spotify $'\uf1bc'" Spotify")${gap}${sc_btn}${gap}$(lb youtube $'\uf16a'" YouTube")${R}"
    b4="${D}"$'\uf2d0'"  ${C}${apps}${R}"
    # as wide as each other, so they stay lined up
    len_of "$b3"; n3=$REPLY; len_of "$b4"; n4=$REPLY
    ((n3 < n4)) && printf -v b3 '%s%*s' "$b3" $((n4 - n3)) ""
    ((n4 < n3)) && printf -v b4 '%s%*s' "$b4" $((n3 - n4)) ""
    row 3 ""; row 4 "$b3"; row 5 "$b4"
    row 6 ""; volrow ""
    barw 4
    ctl "${D} "$'\uf04a'"     "$'\uf04b'"     "$'\uf04e'" ${R}" "${D}-:--  $(printf '─%.0s' $(seq 1 $bw))  -:--${R}"
    sleep 1; continue
  fi

  st=$(playerctl -p "$p" status 2>/dev/null)
  [[ $st == Playing ]] && rm -f "$SC_LOAD"
  [[ $st == Playing && $p != "$last_p" ]] && { last_p=$p; printf '%s\n' "$p" > "$LAST"; }
  artist=$(playerctl -p "$p" metadata artist 2>/dev/null)
  album=$(playerctl -p "$p" metadata album 2>/dev/null)
  art=$(playerctl -p "$p" metadata mpris:artUrl 2>/dev/null)
  url=$(playerctl -p "$p" metadata xesam:url 2>/dev/null)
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
  len=$(playerctl -p "$p" metadata mpris:length 2>/dev/null)
  [[ -e $RUN/drag-seek ]] && bar_hold=1 || bar_hold=0
  pos=$(playerctl -p "$p" position 2>/dev/null)
  pos_at=${EPOCHREALTIME/./}; pos_at=${pos_at:0:-3}
  # Firefox can briefly report no length (e.g. while a video loads): keep the last one for this track
  if [[ $len =~ ^[0-9]+$ ]] && ((len > 0)); then len_key="$p|$title"; len_last=$len
  elif [[ "$p|$title" == "${len_key-}" ]]; then len=$len_last; fi

  # --- vinyl: build once per cover art (in background), spin while playing
  key=$(printf '%s' "${art:-$title}" | md5sum | cut -c1-16); rec=$CACHE/$key
  if [[ ! -f $rec/spin.gif && ! -f $rec/.building ]]; then
    mkdir -p "$rec"; touch "$rec/.building"
    ( "$DIR/make-record.sh" "$art" "$rec" >/dev/null 2>&1; rm -f "$rec/.building" ) &
  fi
  if [[ -f $rec/spin.gif ]]; then
    [[ $st == Playing ]] && img=$rec/spin.gif || img=$rec/still.png
  else img=""; fi
  ((redraw || TW == 0)) && { widest "$title" "$artist" "$album"; beside "$REPLY"; }      # (again below, with all the lines)
  place "$img"; redraw=0

  # --- text
  case $st in Playing) icon=$'';; Paused) icon=$'';; *) icon=$'';; esac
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
  # SoundCloud keeps reporting the song's details during ads; the userscript can see the ad
  if [[ $sname == SoundCloud ]] && ((!generic)) && [[ $(curl -fs --max-time 0.5 "http://127.0.0.1:8974/ad?ch=sc") == 1 ]]; then
    generic=1; title="Advertisement"; artist="Sponsored"; album=""; len=""; pos=""
  fi
  # ads can't be skipped or seeked (Spotify's are .../ad/<id> instead of .../track/<id>)
  ad=$generic
  [[ $sname == Spotify && "$url $(playerctl -p "$p" metadata mpris:trackid 2>/dev/null)" == *[/:]ad[/:]* ]] && ad=1
  pl_name=""; pl_url=""     # Spotify: the playlist it plays from, as told by the Spicetify extension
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
      lf=$CACHE/links/$(printf '%s|%s|%s' "$page" "$title" "$artist" | md5sum | cut -c1-16)
      ((generic)) && lf=/dev/null/none
      sc_track=""; sc_au=""; sc_dur=""; sc_alb=""; sc_alb_url=""
      if [[ -s $lf ]]; then
        mapfile -t res < "$lf"; au=${res[0]}; tu=${res[1]}; dur=${res[2]}
        [[ $dur =~ ^[0-9]+$ ]] && sc_dur=$dur
        [[ $au == https://* ]] && { a_url=$(ob "$au"); sc_au=$au; }
        [[ $tu == https://* && $tu != "$page" ]] && sc_track=$tu
        if [[ -n ${res[3]} && ${res[4]} == https://soundcloud.com/* ]]; then   # album / EP it's on
          sc_alb=${res[3]}; sc_alb_url=${res[4]}; typ=${res[5]^^}; [[ $typ == ALBUM ]] && typ=Album
          [[ ${sc_alb^^} != *"${typ^^}"* ]] && sc_alb="$sc_alb · $typ"
        fi
      elif ((!generic)) && [[ ! -e $lf.lock ]]; then
        mkdir -p "$CACHE/links"; touch "$lf.lock"
        ( out=$("$DIR/uploader.sh" "$sname" "$page" "$title" "$artist")
          [[ $out == https://* || $out == *$'\n'https://* ]] && printf '%s\n' "$out" > "$lf"; sleep 30; rm -f "$lf.lock" ) &
      fi
      t_url=$url ;;
    *) t_url=$url; a_url=""; l_url="" ;;
  esac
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
  # SoundCloud, YouTube: the playlist it plays from, as told by page-volume.user.js (YouTube: else by the address)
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
  if [[ $sname == SoundCloud && $st == Playing ]] && ((!generic)); then   # remember it (see sc_last_view)
    sc_now=$(printf '%s\n' "$title" "$artist" "$album" "$sc_track" "$sc_au" "$sc_alb_url" "$rec" "$sc_dur")
    if [[ $sc_now != "$sc_saved" ]]; then
      printf '%s\n' "$sc_now" > "$SC_LAST.tmp" && mv "$SC_LAST.tmp" "$SC_LAST"; sc_saved=$sc_now; fi
  fi
  [[ $t_url == file://* ]] && t_url=""
  # title/artist/album: long text ping-pongs side to side (see scroll())
  widest "$title" "$artist" "$album" "$pl_name" "$sname"; n=$TX; beside "$REPLY"
  ((n == TX)) || place "$img"
  draw_info() {   # 2 title, 3 artist, 4 album, then the playlist (if any) and the source; $CTRL volume + controls
    local none="${D}"$'\u2014'"${R}" n=5
    row 2 "${M}${B}$(link "$t_url" "${icon}  $(scroll "$title" $((w-3)))")${R}"
    if [[ -n $artist ]]; then row 3 "${C}$(link "$a_url" $'\uf007'"  $(scroll "$artist" $((w-3)))")${R}"
    else row 3 "${D}"$'\uf007'"  ${none}"; fi
    if [[ -n $album ]]; then row 4 "${D}$(link "$l_url" $'\uf51f'"  $(scroll "$album" $((w-3)))")${R}"
    elif [[ $sname == YouTube ]]; then n=4      # hardly ever has one: no line for it
    else row 4 "${D}"$'\uf51f'"  ${none}"; fi
    if [[ -n $pl_name ]]; then   # playlist above the source
      row $((n++)) "${D}$(link "$pl_url" $'\uf03a'"  $(scroll "$pl_name" $((w-3)))")${R}"
    fi
    row $((n++)) "$src_line"
    for ((; n < 7; n++)); do row $n ""; done
  }
  [[ $title != "$last_title" ]] && { tick=0; last_title=$title; }
  src_line="${D}$(link "$focus_url" "${sicon}  ${sname}")${R}"
  # volume slider: the playing app's own volume, click, drag or scroll it
  site=""; [[ $url =~ ^https?://([A-Za-z0-9.-]+) ]] && site=${BASH_REMATCH[1]}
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
    vol_line="${D}"$'\uf028'" ${vbar}${R} ${D}${vtxt}${R}"
  fi
  volrow "$vol_line" "$vpic"
  draw_info
  # SoundCloud doesn't report progress to the browser: use the track page's duration
  # and count elapsed time ourselves (pauses with the player, resets per track,
  # follows seeks made from this panel via $CACHE/seek-<player>)
  now=$EPOCHREALTIME; now=${now/./}; now=${now:0:-3}            # ms
  pos_ms=0; [[ $pos =~ ^([0-9]+)([.]([0-9]+))?$ ]] && { pf=${BASH_REMATCH[3]}000; pos_ms=$((BASH_REMATCH[1] * 1000 + 10#${pf:0:3})); }
  if [[ -z $len || $len == 0 ]] && [[ $sname == SoundCloud && -n $sc_dur ]] && ((!generic)); then
    [[ "$title|$artist" != "$est_key" ]] && { est_key="$title|$artist"; est_ms=0; }
    [[ $st == Playing && -n $est_last ]] && est_ms=$((est_ms + now - est_last))
    if [[ -f $CACHE/seek-$p ]]; then read -r sp < "$CACHE/seek-$p"; rm -f "$CACHE/seek-$p"
      [[ $sp =~ ^[0-9]+$ ]] && est_ms=$((sp * 1000)); fi
    ((est_ms > sc_dur * 1000)) && est_ms=$((sc_dur * 1000))
    len=$((sc_dur * 1000000)); pos=$((est_ms / 1000)); pos_at=$now; pos_ms=$est_ms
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
  save now "$p"$'\n'"$st"$'\n'"${pos:-}"$'\n'"$lpath"$'\n'"$title"$'\n'"$rec"$'\n'"$rec_since"
  if [[ -f $rec/spin.gif && ! -d $rec/frames ]]; then
    mkdir -p "$rec/frames"; ( magick "$rec/spin.gif" -coalesce "$rec/frames/%02d.png" 2>/dev/null ) &
  fi
  # transport buttons + clickable (seekable) progress bar
  O=$'\e]8;;' E=$'\e\\' X=$'\e]8;;\e\\'
  [[ $st == Playing ]] && pp=$'\uf04c' || pp=$'\uf04b'
  # what the player allows right now (MPRIS): unavailable buttons are dimmed and not clickable
  read -r _ can_prev _ can_next _ can_seek _ can_pause _ can_play <<<"$(busctl --user get-property \
    "org.mpris.MediaPlayer2.$p" /org/mpris/MediaPlayer2 org.mpris.MediaPlayer2.Player \
    CanGoPrevious CanGoNext CanSeek CanPause CanPlay 2>/dev/null | tr '\n' ' ')"
  ((ad)) && { can_prev=false; can_next=false; can_seek=false; }
  OFF=$'\e[38;2;70;70;84m'
  btn() { # $1=cmd $2=icon $3=enabled(true/false)
    if [[ $3 == false ]]; then printf '%s %s %s' "$OFF" "$2" "$C"
    else printf '%s %s %s' "${O}musicviz://ctl/$p?cmd=$1${E}" "$2" "${X}"; fi; }
  [[ $st == Playing ]] && pp_ok=${can_pause:-true} || pp_ok=${can_play:-true}
  controls="${C}$(btn previous $'\uf04a' "${can_prev:-true}")   $(btn play-pause "$pp" "$pp_ok")   $(btn next $'\uf04e' "${can_next:-true}")${R}"
  if [[ -n $len && $len -gt 0 && ( -n $pos || -n $hold_key ) ]]; then
    lens=$((len / 1000000)); poss=${pos%.*}; poss=${poss:-0}
    [[ -n $pos ]] && t=$(fmt "$poss") || t="-:--"
    tl=$(fmt "$lens"); tw=$((${#t} > ${#tl} ? ${#t} : ${#tl})); printf -v t '%*s' "$tw" "$t"
    barw "$tw"
    fill=$((poss * bw / lens)); ((fill > bw)) && fill=$bw
    if [[ ! -f $SEEKBAR/$bw.png ]]; then python3 "$DIR/make-seekbar.py" "$bw" "$SEEKBAR" 2>/dev/null; fi
    if [[ -f $SEEKBAR/$bw.png ]]; then
      seek_on=1; seek_b64=$(printf '%s' "$SEEKBAR/$bw.png" | base64 -w0); track_seek "$pos_ms"
    else clear_seek; fi
    bar="$M"
    for ((i = 0; i < bw; i++)); do
      ((i == fill)) && bar+="$D"
      ((i < fill)) && ch='━' || ch='─'
      ((seek_on)) && ch=' '
      if [[ $can_seek == false ]]; then bar+="$ch"
      else bar+="${O}musicviz://seek/$p?pos=$(( (2 * i + 1) * lens / (2 * bw) ))&len=$lens${E}${ch}${X}"; fi
    done
    ctl "$controls" "${D}${t}${R}  ${bar}${R}  ${D}${tl}${R}"; draw_seek
  elif ((ad)); then clear_seek; ctl "$controls" ""
  else   # no length known yet: keep the bar visible, just not clickable
    clear_seek
    barw 4
    ctl "$controls" "${D}-:--  $(printf '─%.0s' $(seq 1 $bw))  -:--${R}"
  fi
  for k in 1 2 3; do sleep 0.25; tick=$((tick + 1)); draw_info; draw_seek; done; sleep 0.25; tick=$((tick + 1))
done
