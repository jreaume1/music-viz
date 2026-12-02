#!/usr/bin/env bash
# Keeps the visualizer running, with the config music-viz prepared (plain cava if visualizer.py can't run)
export MUSICVIZ_CAVA=${MUSICVIZ_CAVA:-/usr/share/music-viz/cava.conf}
while :; do python3 "$(dirname "$(readlink -f "$0")")/visualizer.py" || cava -p "$MUSICVIZ_CAVA"; sleep 2; done
