#!/usr/bin/env bash
# make-record.sh <art-url> <out-dir>
# Builds spin.gif (vinyl with the cover as its label, 33 1/3 rpm) and still.gif.
set -euo pipefail
url=$1; out=$2; mkdir -p "$out"; cd "$out"
rm -f cover.src
case $url in
  file://*) cp "$(python3 -Ic 'import sys,urllib.parse;print(urllib.parse.unquote(sys.argv[1][7:]))' "$url")" cover.src || true ;;
  http*)    rc=0; curl -fsSL --max-time 10 -A 'Mozilla/5.0' -o cover.src "$url" || rc=$?
            # no connection: fail, so that it's tried again. (An error page or a missing image: no cover)
            [[ $rc == 0 || $rc == 22 ]] || exit 1 ;;
esac
# no cover, or not one ImageMagick can read: the plain gradient label
magick identify cover.src >/dev/null 2>&1 ||
  { magick -size 300x300 gradient:"${MUSICVIZ_LABEL:-#bd5eff-#5ef1ff}" cover.src.png && mv cover.src.png cover.src; }
S=320; L=172; H=$((S/2))                         # disc size, label size
# circular label from the cover
magick 'cover.src[0]' -resize ${L}x${L}^ -gravity center -extent ${L}x${L} \
  \( -size ${L}x${L} xc:black -fill white -draw "circle $((L/2)),$((L/2)) $((L/2)),0" \) \
  -alpha off -compose CopyOpacity -composite label.png &
# vinyl base with grooves
grooves=""
for r in $(seq $((L/2+6)) 5 $((H-6))); do grooves+=" circle $H,$H $H,$((H-r))"; done
magick -size ${S}x${S} xc:none -fill '#0c0c10' -draw "circle $H,$H $H,1" \
  -fill none -stroke '#1e1e26' -strokewidth 1 -draw "$grooves" \
  -stroke '#2a2a36' -strokewidth 2 -draw "circle $H,$H $H,2" base.png &
# static sheen (light reflection that stays put while the disc turns)
magick -size ${S}x${S} xc:none -fill 'rgba(255,255,255,0.07)' \
  -draw "path 'M $H,$H L $((S-20)),40 A $H,$H 0 0,1 $((S-4)),$((H-30)) Z'" \
  -draw "path 'M $H,$H L 20,$((S-40)) A $H,$H 0 0,1 4,$((H+30)) Z'" sheen.png &
wait
frame() { # $1=angle $2=outfile
  magick base.png \( label.png -virtual-pixel transparent -distort SRT "$1" \) -gravity center -composite \
    sheen.png -compose Atop -composite -compose Over -fill '#0c0c10' -draw "circle $H,$H $H,$((H-5))" \
    -background none "$2"
}
rm -f f_*
# (each frame's gif on its own: they're made at the same time)
for i in $(seq 0 35); do frame $((i*10)) "$(printf 'f_%02d.gif' $i)" & done; frame 0 still.png & wait
magick -delay 5 -loop 0 f_*.gif -set dispose none -set delay 5 GIF:spin.gif.tmp && mv spin.gif.tmp spin.gif
rm -f f_*
# it can be shown now: the rest is only to keep the cache small
magick spin.gif -layers Optimize GIF:spin.gif.tmp && mv spin.gif.tmp spin.gif
