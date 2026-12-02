#!/usr/bin/env bash
# focus-app.sh <class-regex> [caption-hint]  -> raise + focus a window via a KWin script.
# Prefers a window of that class whose title contains the hint (e.g. the playing tab).
[[ $OSTYPE == darwin* ]] && exec player-app "$1"      # (mac/bin)
qd=$(command -v qdbus6 || command -v qdbus-qt6) || exit 0
cls=$1; hint=$2
js=$(mktemp --suffix=.js)
CLS=$(printf '%s' "$cls" | sed 's/[\\"]/\\&/g'); HINT=$(printf '%s' "$hint" | sed 's/[\\"]/\\&/g')
cat > "$js" <<JS
const re = new RegExp("$CLS", "i"), hint = "$HINT".toLowerCase();
let best = null;
for (const w of workspace.windowList()) {
  if (!w.normalWindow || !re.test(w.resourceClass)) continue;
  if (!best) best = w;
  if (hint && w.caption.toLowerCase().includes(hint)) { best = w; break; }
}
console.info("MVFOCUS pick", best ? best.resourceClass + " / " + best.caption : "none", "re=" + re);
if (best) { best.minimized = false; workspace.raiseWindow(best); workspace.activeWindow = best; }
console.info("MVFOCUS active", workspace.activeWindow ? workspace.activeWindow.resourceClass : "none");
JS
name=musicviz-focus-$$
id=$("$qd" org.kde.KWin /Scripting org.kde.kwin.Scripting.loadScript "$js" "$name")
"$qd" org.kde.KWin "/Scripting/Script$id" org.kde.kwin.Script.run >/dev/null
sleep 0.5; "$qd" org.kde.KWin /Scripting org.kde.kwin.Scripting.unloadScript "$name" >/dev/null
rm -f "$js"
