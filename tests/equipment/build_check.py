"""Compile only. Never copy local credentials or upload a test image."""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "equipment"
CLI = sys.argv[1] if len(sys.argv) > 1 else "arduino-cli"

# Synthetic compile inputs only. No pin mapping or sensor calibration is implied.
def fixture():
    template = (ROOT / "config.example.h").read_text(encoding="utf8")
    for name, value in dict(wiringChecked="true", publishReal="true",
                            trip=1, reset=2, safe=3, led=4, diagnostic=5, adc=32,
                            tripLevel=1, resetLevel=1, safeLevel=1, ledLevel=1,
                            healthyLevel=1, sampleMs=1, debounceMs=1,
                            ssid='"test.invalid"', brokerUri='"mqtt://test.invalid"',
                            ntp='"test.invalid"', calibration="{0,200,1,0,100,10,30,1,2}").items():
        template, n = re.subn(r"(\b" + name + r"(?:\[\])? = )[^,;]+",
                              lambda match: match[1] + str(value), template)
        assert n == 1, name
    return template


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        library = Path(tmp) / "Repair"
        library.mkdir()
        for header in ("defaults.h", "Logic.h", "Repair.h"):
            shutil.copyfile(ROOT / "Repair" / header, library / header)
        for profile in sys.argv[2:] or ("default", "synthetic"):
            if profile not in ("default", "synthetic"):
                raise ValueError(profile)
            if profile == "synthetic":
                (library / "config.local.h").write_text(fixture(), encoding="utf8")
            for model in ("e201", "e202"):
                print(profile, model, flush=True)
                subprocess.run([CLI, "compile", "--fqbn", "esp32:esp32:esp32",
                                "--library", str(library), "--build-path",
                                str(Path(tmp) / profile), str(ROOT / ("equipment_" + model))],
                               check=True)
