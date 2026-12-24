#!/bin/bash
# Open one password-protected MQTT port for the EQ-01 board and the AGV. Run on the central Pi with sudo.
# Usage: eq01_broker.sh on <password hash lines> | off. The local port 1883 stays local and unchanged.
set -eu
conf=/etc/mosquitto/conf.d/repair-eq01.conf
if test "$1" = off; then
  rm -f "$conf"; systemctl restart mosquitto; echo "EQ01_BROKER_OFF"; exit 0
fi
if grep -rhsE '^\s*(listener|port|per_listener_settings)\b' /etc/mosquitto --include='*.conf' --exclude=repair-eq01.conf; then
  echo "EQ01_BROKER_STOPPED: this Pi already has its own listener settings, nothing was changed"; exit 3
fi
printf '%s\n' "$2" > /etc/mosquitto/repair-eq01.passwd
cat > /etc/mosquitto/repair-eq01.acl <<ACL
user eq01
topic write repair/equipment/EQ-01/status
topic readwrite repair/equipment/fault

user agv01
topic read repair/agv/AGV-01/command
topic write repair/agv/AGV-01/status
topic write repair/agv/AGV-01/result
topic write repair/agv/AGV-01/telemetry
topic write repair/agv/AGV-01/availability
ACL
chown root:mosquitto /etc/mosquitto/repair-eq01.passwd /etc/mosquitto/repair-eq01.acl
chmod 640 /etc/mosquitto/repair-eq01.passwd /etc/mosquitto/repair-eq01.acl
cat > "$conf" <<CONF
per_listener_settings true
listener 1883 127.0.0.1
allow_anonymous true
listener 1884 0.0.0.0
allow_anonymous false
password_file /etc/mosquitto/repair-eq01.passwd
acl_file /etc/mosquitto/repair-eq01.acl
CONF
if ! systemctl restart mosquitto || ! { sleep 2; systemctl is-active --quiet mosquitto; }; then
  journalctl -u mosquitto -n 8 --no-pager
  rm -f "$conf"; systemctl reset-failed mosquitto || true; systemctl restart mosquitto
  echo "EQ01_BROKER_FAILED: the former settings are back"; exit 4
fi
ss -ltn | grep -E ':(1883|1884) '
echo EQ01_BROKER_OK
