import argparse
import json
from pathlib import Path

from central.dashboard import Dashboard, QtCore, QtWidgets, Signals, attach_web
from central.mqtt_client import Broker
from central.scheduler import Central


def main():
    from central.vision import panel
    parser = argparse.ArgumentParser()
    panel.options(parser)
    parser.add_argument("--fullscreen", action="store_true")
    parser.add_argument("--mock-devices", action="store_true",
                        help="run mock equipment and AGV beside the dashboard, with LCD fault buttons")
    parser.add_argument("--capture", type=Path, help="save this Qt window only, after startup")
    parser.add_argument("--web", type=int, default=0, help="optional loopback HTTP port")
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("config.example.json"))
    args = parser.parse_args()
    cfg = json.loads(args.config.read_text(encoding="utf8"))
    app = QtWidgets.QApplication([])
    signals = Signals()
    broker = Broker(signals)
    model = Central(cfg, broker.publish, str(Path(__file__).with_name("events.sqlite")))
    window = Dashboard(model, signals)
    panel.attach(window, args)
    devices = None
    if args.mock_devices:
        from central.mock_devices import MockDevices
        devices = MockDevices(window, cfg)
    viewer = attach_web(window, "MQTT MOCK" if devices else "MQTT", args.web)
    window.showFullScreen() if args.fullscreen else window.show()
    broker.start(cfg)
    if args.capture:
        QtCore.QTimer.singleShot(3000, lambda: window.grab().save(str(args.capture)))
    try:
        return (app.exec if hasattr(app, "exec") else app.exec_)()
    finally:
        if devices:
            devices.close()
        if viewer:
            viewer.close()
        broker.close()
        model.db.close()


if __name__ == "__main__":
    raise SystemExit(main())
