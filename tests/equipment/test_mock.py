import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from common.mqtt import decode, TOPICS


class Firmware(unittest.TestCase):
    def test_mock(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "mock.exe"
            compiler = [os.getenv("CXX", "g++")]
            if compiler == ["zig"]:
                compiler = [sys.executable, "-m", "ziglang", "c++", "-nostdlib++"]
            subprocess.run(compiler + ["-std=c++17", str(Path(__file__).with_name("mock.cpp")),
                                       "-o", str(exe)], check=True)
            lines = subprocess.check_output([str(exe)]).splitlines()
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
