#!/usr/bin/env bash
# Keeps the visualizer running, with the config music-viz prepared
while :; do cava -p "${MUSICVIZ_CAVA:-/usr/share/music-viz/cava.conf}"; sleep 2; done
