#!/bin/bash
# Start this release on the LCD at every desktop login. No sudo, one user unit.
# Usage, from the release directory: bash central/autostart.sh [on|off] [sim|mqtt]
set -eu
cd "$(dirname "$0")/.."
export XDG_RUNTIME_DIR="/run/user/$(id -u)"
export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
unit="$HOME/.config/systemd/user/repair-central.service"

if test "${1:-on}" = off; then
  systemctl --user disable --now repair-central
  echo "AUTOSTART_OFF (unit file kept: $unit)"
  exit 0
fi

test -f central/lcd.sh
mkdir -p "$(dirname "$unit")"
cat > "$unit" <<UNIT
[Unit]
Description=RE:PAIR central dashboard (SIMULATION)
StartLimitIntervalSec=0

[Service]
WorkingDirectory=$PWD
ExecStart=/bin/bash $PWD/central/lcd.sh ${2:-sim}
# The Wayland socket appears after login, so early attempts may fail.
# A normal exit from the dashboard is respected.
Restart=on-failure
RestartSec=3

[Install]
WantedBy=default.target
UNIT
systemctl --user daemon-reload
# The manually launched copy would hold the web port and the database.
if systemctl --user is-active --quiet repair-lcd; then
  systemctl --user stop repair-lcd
fi
systemctl --user enable repair-central
systemctl --user restart repair-central
sleep 7
echo "dashboard: $(systemctl --user is-enabled repair-central) $(systemctl --user is-active repair-central) restarts=$(systemctl --user show -p NRestarts --value repair-central)"
echo "mosquitto: $(systemctl is-enabled mosquitto || true) $(systemctl is-active mosquitto || true)"
echo "autologin: $(grep -hsE '^autologin-user=' /etc/lightdm/lightdm.conf /etc/lightdm/lightdm.conf.d/*.conf | tail -1 || true)"
echo "blanking: $(pgrep -a swayidle || echo none)"
python3 -c 'import json,urllib.request as u; d=json.load(u.urlopen("http://127.0.0.1:8765/status.json",timeout=4)); print("web:",d["source"],d["mode"],"connected="+str(d["connected"]))'
echo AUTOSTART_OK
