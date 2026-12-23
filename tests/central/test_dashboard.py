import importlib.util
import json
import os
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from central.scheduler import Central, stamp
from common.mqtt import PREFIX, TOPICS


@unittest.skipUnless(any(importlib.util.find_spec(p) for p in ("PySide6", "PySide2"))
                     and importlib.util.find_spec("paho"), "requires PySide and paho-mqtt")
class DashboardTest(unittest.TestCase):
    def test_callbacks_and_controls(self):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from central.dashboard import Dashboard, QtWidgets, Signals
        from central.mqtt_client import Broker
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        signals = Signals()
        broker = Broker(signals)
        cfg = json.loads(Path("central/config.example.json").read_text(encoding="utf8"))
        c = Central(cfg, Mock(return_value=True), ":memory:")
        self.addCleanup(c.db.close)
        window = Dashboard(c, signals)
        window.show()
        self.addCleanup(window.close)
        client = Mock()
        client.subscribe.return_value = (0, 1)
        reasons = [SimpleNamespace(value=qos) for _, qos in broker.subscriptions]

        def callbacks():
            broker.connect(client, None, None, SimpleNamespace(is_failure=False), None)
            broker.client.on_subscribe(client, None, 1, reasons, None)
            frame = dict(agv_id="AGV-01", boot_id="b", execution_mode="SIMULATION",
                         timestamp=stamp(c.utc()), status="online")
            msg = SimpleNamespace(topic=PREFIX + "availability", retain=False,
                                  payload=json.dumps(frame).encode())
            broker.client.on_message(None, None, msg)

        worker = threading.Thread(target=callbacks)
        worker.start()
        worker.join()
        self.assertFalse(c.connected)
        app.processEvents()
        self.assertEqual(c.boot, "b")
        self.assertEqual(len(client.subscribe.call_args.args[0]), len(TOPICS) - 1)
        window.refresh()
        self.assertIn("접속 번호 b", window.summary.text())
        from simulator.equipment import Equipment
        sensor = Equipment("EQ-01", "esp")
        status, _ = sensor.sample("FAULT", True, stamp(c.utc()), {})
        topic = "repair/equipment/EQ-01/status"
        signals.message.emit(topic, json.dumps(status).encode(), True)
        window.refresh()
        self.assertIn("저장된 값", window.summary.text())
        signals.message.emit(topic, json.dumps(status).encode(), False)
        window.refresh()
        self.assertIn("EQ-01 보호 정지 설비    실시간", window.summary.text())
        original_utc = c.utc
        c.utc = lambda: original_utc() + 11
        window.refresh()
        self.assertIn("EQ-01 보호 정지 설비    신호 끊김", window.summary.text())
        c.utc = original_utc
        buttons = {b.text(): b for b in window.findChildren(QtWidgets.QPushButton)}
        window.touch.pad.press("LEFT")
        window.touch.pad.release()
        c.publish.assert_not_called()
        buttons["STOP"].click()
        self.assertEqual(json.loads(c.publish.call_args.args[1])["cmd_string"], "STOP")
        reasons[0].value = 128
        broker.client.on_subscribe(client, None, 1, reasons, None)
        self.assertFalse(c.connected)
        broker.client.on_disconnect()
        self.assertFalse(c.connected)
