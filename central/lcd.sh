#!/bin/bash
# Run as the local desktop user. Do not inherit SSH X11 forwarding.
set -euo pipefail
cd "$(dirname "$0")/.."
export XDG_RUNTIME_DIR="/run/user/$(id -u)"
export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
export WAYLAND_DISPLAY=wayland-0
export QT_QPA_PLATFORM=wayland
unset DISPLAY
test -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" || { echo "Log in to the Pi desktop first"; exit 1; }
mkdir -p central/build
case "${1:-demo}" in
  demo) exec python3 -B -m central.demo --fullscreen --save-demo --capture central/build/lcd.png ;;
  sim) exec python3 -B -m central.main --mock-devices --fullscreen --web 8765 --capture central/build/lcd.png --config "${2:-central/config.example.json}" ;;
  mqtt) exec python3 -B -m central.main --fullscreen --web 8765 --capture central/build/lcd.png --config "${2:-central/config.example.json}" ;;
  *) echo "Use demo, sim (mock devices) or mqtt (external devices)"; exit 2 ;;
esac
