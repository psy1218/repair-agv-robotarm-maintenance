#!/bin/bash
set -u
hostname
cat /etc/os-release
uname -m
hostname -I
python3 -V
timedatectl show -p NTPSynchronized
loginctl list-sessions --no-legend
systemctl is-active mosquitto
systemctl --user show-environment | grep -E '^(DISPLAY|WAYLAND_DISPLAY|XDG_SESSION_TYPE|XDG_CURRENT_DESKTOP)='
ls -l /run/user/$(id -u)/wayland-* 2>/dev/null
for screen in /sys/class/drm/*/status; do
  if grep -q '^connected$' "$screen"; then
    echo "$screen"
    head -5 "${screen%/*}/modes"
  fi
done
apt-cache policy python3-pyside2.qtwidgets python3-pyside6.qtwidgets python3-paho-mqtt python3-venv mosquitto mosquitto-clients fonts-noto-cjk
python3 - <<'PY'
import importlib.util
for name in ('PySide2','PySide6','PyQt5','PyQt6','paho'):
    print(name, bool(importlib.util.find_spec(name)))
PY
ss -ltn | grep -E ':(1883|18884|8765) ' || true
sudo -n -l >/dev/null 2>&1 && echo 'sudo policy accessible' || true
echo PROBE_DONE
echo "== mosquitto since boot"
{ journalctl -u mosquitto -b --no-pager -n 25 2>/dev/null; tail -n 25 /var/log/mosquitto/mosquitto.log 2>/dev/null; } || true
