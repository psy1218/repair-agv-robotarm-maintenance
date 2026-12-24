"""Assemble a new release from an explicit list, never include secrets or databases."""
from io import BytesIO
from pathlib import Path
import tarfile
import sys

FILES = """central/dashboard.py central/touch.py central/camera.py central/recorder.py central/camera_page.py central/camera_detail.py central/camera_log.py central/demo.py central/mock_peer.py central/mock_devices.py central/mock_readings.py central/floor.py central/main.py
central/mqtt_client.py central/scheduler.py central/config.example.json central/web/viewer.py
central/vision/panel.py central/lcd.sh central/launch_pi.sh central/autostart.sh central/pi_probe.sh central/pi_check.sh central/eq01_broker.sh
common/mqtt.py common/constants.py common/messages.schema.json common/interfaces.py
simulator/equipment.py tests/central/mosquitto_check.py tests/central/test_demo.py
tests/central/test_dashboard.py simulator/agv_simulator.py agv/navigation_adapter.py
common/protocol.py""".split()


if __name__ == "__main__":
    with tarfile.open(sys.argv[1], "x:gz") as out:
        for name in FILES:
            data = Path(name).read_bytes().replace(b"\r\n", b"\n")
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o755 if name.endswith(".sh") else 0o644
            out.addfile(info, BytesIO(data))
