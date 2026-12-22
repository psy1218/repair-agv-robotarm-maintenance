"""Optional Qt status panel. Never writes to the central model or MQTT."""
import json
from pathlib import Path
import threading
import time

from central.dashboard import QtCore, QtWidgets


def options(parser, allow_camera=False):
    sources = ["mock", "saved"]
    if allow_camera:
        sources.append("picamera2")
    parser.add_argument("--vision", choices=sources)
    parser.add_argument("--vision-config", type=Path, default=Path(__file__).with_name("example.json"))
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--frames", type=Path)


class Worker:
    def __init__(self, args):
        self.args = args
        self.stop = threading.Event()
        self.blocked = threading.Event()
        self.clock = time.perf_counter
        self.latest = None
        self.ttl = 1.0

    def run(self):
        stream = None
        try:
            from central.vision import inputs
            from central.vision.analyzer import Analyzer
            args = self.args
            cfg = json.loads(args.vision_config.read_text(encoding="utf8"))
            if args.vision == "mock":
                ref, stream = inputs.mock_reference(), inputs.mock()
            else:
                if not args.reference:
                    raise ValueError("--reference required")
                ref = inputs.load(args.reference)
                if args.vision == "saved":
                    if not args.frames:
                        raise ValueError("--frames required")
                    stream = inputs.saved(args.frames)
                elif args.vision == "picamera2":
                    if hasattr(time, "CLOCK_BOOTTIME"):
                        self.clock = lambda: time.clock_gettime(time.CLOCK_BOOTTIME)
                    stream = inputs.camera(ref.shape[1::-1], cfg.get("controls", {}))
                else:
                    raise ValueError("unknown input")
            detector = Analyzer(ref, cfg)
            self.ttl = cfg["ttl_sec"]
            while not self.stop.is_set():
                image, captured, blocked = next(stream)
                result = detector.observe(image, captured, self.clock(), blocked or self.blocked.is_set())
                self.latest = (captured, result, None)
                if self.stop.wait(0.25):
                    break
        except StopIteration:
            self.latest = (None, None, "재생 종료")
        except Exception as exc:
            self.latest = (None, None, f"{type(exc).__name__} {exc}"[:140])
        finally:
            if stream is not None:
                stream.close()

    def describe(self, now):
        if self.blocked.is_set():
            return "INVALID · TOOL"
        current = self.latest
        if current is None:
            return "INVALID · 입력 대기"
        captured, result, error = current
        if error:
            return "INVALID · " + error
        if not 0 <= now - captured <= self.ttl:
            return "INVALID · STALE"
        pct = "—" if result.dark_pct is None else f"{result.dark_pct:.1f}%"
        change = "—" if result.mean_change is None else f"{result.mean_change:.1f}"
        return (f"{result.state} · {'유효' if result.valid else '무효'} · 어두운 면적 {pct} · "
                f"평균 변화 {change} · {result.reason}")


def attach(window, args):
    if not args.vision:
        return
    worker = Worker(args)
    label = QtWidgets.QLabel()
    label.setTextFormat(QtCore.Qt.PlainText)
    label.setWordWrap(True)
    label.setStyleSheet("background:#162237;color:#c4ebff;padding:10px")
    window.layout().insertWidget(0, label)
    block = QtWidgets.QCheckBox("영상 판정 보류 · 팔 또는 도구가 창을 가리는 동안")
    block.toggled.connect(lambda checked: worker.blocked.set() if checked else worker.blocked.clear())
    window.layout().insertWidget(1, block)

    def refresh():
        label.setText(f"EQ-02 영상 참고용 [{args.vision}] · " + worker.describe(worker.clock()))

    window.timer.timeout.connect(refresh)
    QtWidgets.QApplication.instance().aboutToQuit.connect(worker.stop.set)
    refresh()
    threading.Thread(target=worker.run, name="e202-vision", daemon=True).start()
    return worker
