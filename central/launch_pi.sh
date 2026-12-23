#!/bin/bash
set -eu
mode="${1:-demo}"
cd "$(dirname "$0")/.."
export XDG_RUNTIME_DIR="/run/user/$(id -u)"
export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
bash central/pi_probe.sh
bash central/pi_check.sh || echo PI_CHECK_FAILED
mkdir -p central/build
# Stops the autostarted copy for this session only. It stays enabled for the next login.
if systemctl --user is-active --quiet repair-central; then
    systemctl --user stop repair-central
fi
if systemctl --user is-active --quiet repair-lcd; then
    systemctl --user stop repair-lcd
fi
systemd-run --user --collect --unit="repair-lcd" --working-directory="$PWD" /bin/bash "$PWD/central/lcd.sh" "$mode"
sleep 7
journalctl --user -u repair-lcd --no-pager -n 15 || true
systemctl --user is-active repair-lcd
if test -s central/build/lcd.png; then
  echo LCD_CAPTURE
  base64 -w0 central/build/lcd.png
  echo
  echo LCD_DONE
fi
if test -s central/build/camera.png; then
  echo CAMERA_CAPTURE
  base64 -w0 central/build/camera.png
  echo
  echo CAMERA_DONE
fi
python3 -c 'import json,urllib.request; print(json.load(urllib.request.urlopen("http://127.0.0.1:8765/status.json", timeout=3))["source"])'
