#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD"
export PYTHONDONTWRITEBYTECODE=1
export PATH="$PATH:/usr/sbin"
export PYTHONWARNINGS="ignore::DeprecationWarning"
python3 -c 'from central.dashboard import QtCore; import paho.mqtt.client as m; print(QtCore.__name__, QtCore.qVersion(), m.CallbackAPIVersion.VERSION2)'
systemctl is-active mosquitto || true
command -v mosquitto
ss -ltn | grep ':1883 ' || true
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests/central -p test_dashboard.py
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests/central -p test_demo.py
python3 tests/central/mosquitto_check.py
echo PI_CHECK_OK
