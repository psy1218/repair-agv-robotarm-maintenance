import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from common.mqtt import decode, TOPICS
from build_check import fixture, ROOT


class Firmware(unittest.TestCase):
    def run_cpp(self, source):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "mock.exe"
            if source == "device.cpp":
                for header in ("Logic.h", "Repair.h"):
                    shutil.copyfile(ROOT / "Repair" / header, Path(tmp) / header)
                for name in ("Arduino.h", "WiFi.h", "Preferences.h", "mqtt_client.h", "esp_sntp.h"):
                    (Path(tmp) / name).touch()
                (Path(tmp) / "config.local.h").write_text(fixture(), encoding="utf8")
            compiler = [os.getenv("CXX", "g++")]
            if compiler == ["zig"]:
                compiler = [sys.executable, "-m", "ziglang", "c++"]
            subprocess.run(compiler + ["-std=c++17", "-I", tmp, str(Path(__file__).with_name(source)),
                                       "-o", str(exe)], check=True)
            return subprocess.check_output([str(exe)]).splitlines()

    def test_device(self):
        frames = []
        for line in self.run_cpp("device.cpp"):
            topic, body = line.split(b" ", 1)
            frames.append(decode(topic.decode(), body, "REAL"))
        self.assertEqual([f["status"] for f in frames], ["NORMAL", "NORMAL", "FAULT", "FAULT"])
        self.assertEqual(frames[2]["event_id"], frames[3]["event_id"])
        self.assertIn("priority", frames[3])

    def test_mock(self):
        lines = self.run_cpp("mock.cpp")
        self.assertEqual(len(lines), 10)
        for i, target in enumerate(("EQ-01", "EQ-02")):
            status = "repair/equipment/{}/status".format(target)
            fault = "repair/equipment/fault"
            topics = [status, fault, fault, status, status]
            frames = [decode(t, line, "SIMULATION", retained=TOPICS[t][2])
                      for t, line in zip(topics, lines[i*5:])]
            self.assertEqual(len({f["event_id"] for f in frames[:4]}), 1)
            self.assertEqual([f["sequence"] for f in frames], [1, 1, 2, 3, 4])
            self.assertFalse(frames[3]["sensor_valid"])
            self.assertEqual(frames[4]["status"], "NORMAL")
            self.assertNotIn("event_id", frames[4])
