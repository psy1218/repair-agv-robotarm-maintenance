#!/bin/bash
# Start the EQ-02 camera with its central display at every desktop login. No sudo, one user unit.
# Usage, from the directory with the eq02_*.py files: bash eq02_autostart.sh [on|off] [central IP]
set -eu
cd "$(dirname "$0")"
export XDG_RUNTIME_DIR="/run/user/$(id -u)"
export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
unit="$HOME/.config/systemd/user/eq02-camera.service"

if test "${1:-on}" = off; then
  systemctl --user disable --now eq02-camera
  echo "AUTOSTART_OFF (unit file kept: $unit)"
  exit 0
fi

mkdir -p "$(dirname "$unit")"
central="${2:-172.20.10.3}"
led=""
grep -qs -- ' --led$' "$unit" && led=" --led"
write_unit() {
cat > "$unit" <<UNIT
[Unit]
Description=RE:PAIR EQ-02 inspection camera
StartLimitIntervalSec=0

[Service]
WorkingDirectory=$PWD
Environment=DISPLAY=:0 WAYLAND_DISPLAY=wayland-0 PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 -B $PWD/eq02_detect.py --stream 8770 --allow $central 127.0.0.1$led
StandardOutput=append:$PWD/camera.log
StandardError=append:$PWD/camera.log
# The desktop or the camera may not be ready yet. Quitting with Q is respected.
Restart=on-failure
RestartSec=3

[Install]
WantedBy=default.target
UNIT
systemctl --user daemon-reload
}
write_unit
systemctl --user enable eq02-camera
# The copy started by hand for the first trial holds the camera.
systemctl --user stop eq02-live 2>/dev/null || true
systemctl --user stop eq02-camera 2>/dev/null || true
sleep 1
if pgrep -af 'python3.*eq02'; then
  echo "CAMERA_BUSY: press Q in that window, the service starts at the next login or with"
  echo "systemctl --user start eq02-camera"
  exit 3
fi
# Red then green, 2 s each. Without working LED pins the camera still starts, only without --led.
if timeout 20 python3 -B eq02_detect.py --led-test; then led=" --led"; echo LED_ON; else led=""; echo LED_OFF; fi
write_unit
systemctl --user start eq02-camera
sleep 9
echo "camera: $(systemctl --user is-enabled eq02-camera) $(systemctl --user is-active eq02-camera) restarts=$(systemctl --user show -p NRestarts --value eq02-camera)"
echo "autologin: $(grep -hsE '^autologin-user=' /etc/lightdm/lightdm.conf /etc/lightdm/lightdm.conf.d/*.conf | tail -1 || true)"
tail -n 5 camera.log || true
python3 -c 'import urllib.request as u; r=u.urlopen("http://127.0.0.1:8770/frame",timeout=4); print("frame:",r.status,r.headers["X-Frame"][:120])'
echo AUTOSTART_OK
