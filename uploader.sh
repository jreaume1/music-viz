#!/usr/bin/env bash
# uploader.sh <YouTube|SoundCloud> <page-url> <title> <artist>
# Prints 7 lines (empty if unknown):
#   uploader-url / track-url / duration-seconds / album-title / album-url / album-type / cover-url
# uploader.sh <YouTubeList|SoundCloudList> <page-url>   prints the playlist's name (nothing if unknown),
#                                                      then album, ep, ... if it's one of those (SoundCloud)
src=$1 page=$2 title=$3 artist=$4
UA='Mozilla/5.0'
CACHE=${XDG_CACHE_HOME:-$HOME/.cache}/music-viz
enc() { python3 -Ic 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1],safe=""))' "$1"; }
oembed() { curl -fsS --max-time 10 "$1?format=json&url=$(enc "$2")" |
  python3 -Ic 'import json,sys;print(json.load(sys.stdin).get("author_url",""))' 2>/dev/null; }

# SoundCloud web-API client id (the one soundcloud.com itself uses); cached, refreshed on failure
sc_cid() {
  local f=$CACHE/sc_client_id js cid
  [[ $1 != refresh && -s $f ]] && { cat "$f"; return; }
  for js in $(curl -fsSL --max-time 10 -A "$UA" https://soundcloud.com/ | grep -oE 'https://a-v2\.sndcdn\.com/assets/[^"]+\.js' | tac); do
    cid=$(curl -fsSL --max-time 10 -A "$UA" "$js" | grep -oE 'client_id:"[A-Za-z0-9]{32}"' | head -1 | cut -d'"' -f2)
    [[ -n $cid ]] && { mkdir -p "$CACHE"; echo "$cid" > "$f"; echo "$cid"; return; }
  done
}
sc_api() { # $1 = path?query  (retries once with a fresh client id)
  local cid out
  cid=$(sc_cid); out=$(curl -fsS --max-time 10 -A "$UA" "https://api-v2.soundcloud.com$1&client_id=$cid") ||
    { cid=$(sc_cid refresh); out=$(curl -fsS --max-time 10 -A "$UA" "https://api-v2.soundcloud.com$1&client_id=$cid"); }
  printf '%s' "$out"
}

name() { python3 -Ic 'import json,sys,unicodedata
d=json.load(sys.stdin); t="".join(c for c in d.get("title") or "" if unicodedata.category(c)[0] != "C")[:120].strip()
if t: print(t); print(d.get("set_type") or ("album" if d.get("is_album") else ""))' 2>/dev/null; }

case $src in
  YouTubeList)    curl -fsS --max-time 10 "https://www.youtube.com/oembed?format=json&url=$(enc "$page")" 2>/dev/null | name ;;
  SoundCloudList) sc_api "/resolve?url=$(enc "$page")" 2>/dev/null | name ;;
  YouTube)
    [[ -n $page ]] && au=$(oembed https://www.youtube.com/oembed "$page")
    printf '%s\n%s\n\n\n\n\n\n' "$au" "$page" ;;
  SoundCloud)
    tu=""
    # 1) tab is on the track's own page (soundcloud.com/<user>/<track>)
    path=${page#https://soundcloud.com/}; path=${path%%\?*}
    if [[ $path == */* && ! $path =~ ^(discover|stream|feed|you|search|charts|upload|messages|notifications|settings|tags|stations)(/|$) &&
          ! $path =~ ^[^/]+/(sets|albums|tracks|popular-tracks|reposts|likes|followers|following|comments)(/|$) ]]; then
      tu=$page
      # ...unless SoundCloud went on to the next song and left the tab where it was: that page is another track's
      other=$(sc_api "/resolve?url=$(enc "$tu")" | python3 -Ic '
import json, sys
t = json.load(sys.stdin).get("title", "").strip().lower()
print(1 if t and t != sys.argv[1].strip().lower() else "")' "$title" 2>/dev/null)
      [[ -n $other ]] && tu=""      # (its title unknown, the API out of reach: the page it is)
    fi
    if [[ -z $tu ]]; then
      # 2) playing from a feed: find the track by exact title on the search page
      html=$(curl -fsSL --max-time 10 -A "$UA" "https://soundcloud.com/search/sounds?q=$(enc "$title $artist")")
      tpath=$(python3 -Ic '
import re, sys, html as H
t = sys.argv[1].strip().lower()
hits = [(m[0], H.unescape(m[1]).strip().lower())
        for m in re.findall(r"<li><h2><a href=\"/([^\"/]+/[^\"]+)\">([^<]*)</a>", sys.stdin.read())]
exact = [u for u, x in hits if x == t]
print(exact[0] if exact else "")' "$title" <<<"$html")
      [[ -n $tpath ]] && tu=https://soundcloud.com/$tpath
    fi
    if [[ -n $tu ]]; then
      # track details + the album/EP it's on, from SoundCloud's web API
      sc_api "/resolve?url=$(enc "$tu")" > "$CACHE/.sc_track.$$"
      id=$(python3 -Ic 'import json,sys;d=json.load(open(sys.argv[1]));print(d.get("id",""))' "$CACHE/.sc_track.$$" 2>/dev/null)
      # the track's artwork, else the uploader's picture (as SoundCloud shows it), at 500x500
      cover=$(python3 -Ic '
import json,re,sys
d=json.load(open(sys.argv[1])); u=d.get("artwork_url") or (d.get("user") or {}).get("avatar_url") or ""
print(re.sub(r"-(large|t\d+x\d+|crop|original)\.(jpg|png)$", r"-t500x500.\2", u) if u.startswith("https://") else "")' "$CACHE/.sc_track.$$" 2>/dev/null)
      python3 -Ic '
import json,sys
d=json.load(open(sys.argv[1])); u=d.get("user",{})
print(u.get("permalink_url","")); print(d.get("permalink_url",sys.argv[2])); print(int(d.get("full_duration") or d.get("duration") or 0)//1000 or "")
' "$CACHE/.sc_track.$$" "$tu" 2>/dev/null || printf '\n%s\n\n' "$tu"
      rm -f "$CACHE/.sc_track.$$"
      if [[ -n $id ]]; then
        sc_api "/tracks/$id/albums?limit=1" | python3 -Ic '
import json,sys
c=json.load(sys.stdin).get("collection",[])
if c: print(c[0]["title"]); print(c[0]["permalink_url"]); print(c[0].get("set_type") or "album")
else: print(); print(); print()' 2>/dev/null || printf '\n\n\n'
      else printf '\n\n\n'; fi
      printf '%s\n' "$cover"
    else
      # 3) unknown track: best guess at the uploader only
      user=$(curl -fsSL --max-time 10 -A "$UA" "https://soundcloud.com/search/people?q=$(enc "$artist")" |
             grep -oE '<li><h2><a href="/[^"/]+">' | head -1 | sed -E 's#.*href="/([^"]+)".*#\1#')
      printf '%s\n\n\n\n\n\n\n' "${user:+https://soundcloud.com/$user}"
    fi ;;
esac
