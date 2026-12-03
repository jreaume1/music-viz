#!/bin/sh
# Installs what the panel needs on macOS, and the music-viz command. Run it again after an update. See README.md.
[ "$(uname)" = Darwin ] || { echo "This is for macOS." >&2; exit 1; }
mac=$(cd "$(dirname "$0")" && pwd -P) || exit 1
case $mac in *[!A-Za-z0-9._/+-]*) echo "Please move this folder: its path has spaces or special characters ($mac)" >&2; exit 1 ;; esac
for brew in "$(command -v brew)" /opt/homebrew/bin/brew /usr/local/bin/brew; do [ -x "$brew" ] && break; done
[ -x "$brew" ] || { echo "Install Homebrew first: https://brew.sh" >&2; exit 1; }
export HOMEBREW_NO_INSTALL_UPGRADE=1
"$brew" install bash cava coreutils flock gnu-sed imagemagick media-control python3 || exit 1
[ -d /Applications/kitty.app ] || [ -d "$HOME/Applications/kitty.app" ] || "$brew" install --cask kitty || exit 1
"$brew" list --cask font-fira-code-nerd-font >/dev/null 2>&1 || "$brew" install --cask font-fira-code-nerd-font || echo "The font isn't installed: the icons may be missing."

"$brew" list --cask font-fontawesome >/dev/null 2>&1 || "$brew" install --cask font-fontawesome || echo "The Font Awesome font isn't installed: some icons may be missing."

app=$mac/build/music-viz.app/Contents bin=$mac/build/music-viz.app/Contents/MacOS/music-viz-helper
if [ ! -x "$bin" ] || [ "$mac/helper.m" -nt "$bin" ] || [ "$mac/Info.plist" -nt "$bin" ]; then
  echo "Building the helper..."
  mkdir -p "$app/MacOS" && cp "$mac/Info.plist" "$app/Info.plist"
  if clang -O2 -fobjc-arc -Wall -o "$bin.new" "$mac/helper.m" -framework AppKit -framework AudioToolbox -framework CoreAudio 2>"$mac/build/log"; then
    mv "$bin.new" "$bin" && codesign --force --sign - "$mac/build/music-viz.app"
    echo "Built. If macOS allowed an older one to record, it asks again."
  else
    cat "$mac/build/log"
    echo "The helper didn't build: the panel runs, but the visualizer and the scratching stay silent. Please report the lines above."
  fi
fi

cmd=$("$brew" --prefix)/bin/music-viz
if [ -e "$cmd" ] && ! grep -q '/mac/music-viz"' "$cmd"; then echo "$cmd is something else: start the panel with $mac/music-viz"
else printf '#!/bin/sh\nexec "%s/music-viz" "$@"\n' "$mac" > "$cmd" && chmod 755 "$cmd" && echo "Done. Play something and run: music-viz"; fi
