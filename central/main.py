import argparse
import json
from pathlib import Path

from central.dashboard import Dashboard, QtWidgets, Signals
from central.mqtt_client import Broker
from central.scheduler import Central


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("config.example.json"))
    cfg = json.loads(parser.parse_args().config.read_text(encoding="utf8"))
    app = QtWidgets.QApplication([])
    signals = Signals()
    broker = Broker(signals)
    model = Central(cfg, broker.publish, str(Path(__file__).with_name("events.sqlite")))
    window = Dashboard(model, signals)
    window.show()
    broker.start(cfg)
    try:
        return (app.exec if hasattr(app, "exec") else app.exec_)()
    finally:
        broker.close()
        model.db.close()


if __name__ == "__main__":
    raise SystemExit(main())
