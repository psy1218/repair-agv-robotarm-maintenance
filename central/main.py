import argparse
import json
from pathlib import Path
import signal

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
    parser.add_argument("--camera", help="EQ-02 camera Pi as host:port, overrides the config; empty disables")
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
    address = cfg.get("camera") if args.camera is None else args.camera
    feed = None
    if address:
        from central import camera
        feed = camera.attach(window, address)
    devices = None
    if args.mock_devices:
        from central.mock_devices import MockDevices
        devices = MockDevices(window, cfg)
    viewer = attach_web(window, "MQTT MOCK" if devices else "MQTT", args.web)
    window.showFullScreen() if args.fullscreen else window.show()
    broker.start(cfg)
    # systemd stops the app with SIGTERM. Leave normally, so a running recording is completed.
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    if args.capture:
        QtCore.QTimer.singleShot(3000, lambda: window.grab().save(str(args.capture)))
        if feed:
            # The page keeps its real LCD size only while it is on screen.
            def capture_camera():
                window.detail_button.click()
                QtCore.QTimer.singleShot(1500, save_camera)

            def save_camera():
                window.grab().save(str(args.capture.with_name("camera.png")))
                window.camera_detail.leave()
            QtCore.QTimer.singleShot(3200, capture_camera)
    try:
        return (app.exec if hasattr(app, "exec") else app.exec_)()
    finally:
        if getattr(window, "recorder", None):
            window.recorder.stop()
        if feed:
            feed.close()
            window.camera_detail_feed.close()
        if devices:
            devices.close()
        if viewer:
            viewer.close()
        broker.close()
        model.db.close()


if __name__ == "__main__":
    raise SystemExit(main())
