"""Linux bench. Only connects to the private broker this process starts."""
import json
import os
from pathlib import Path
from queue import SimpleQueue
import secrets
import subprocess
import tempfile
import time
from types import SimpleNamespace

import paho.mqtt.client as mqtt
from central.mqtt_client import Broker
from central.scheduler import Central, stamp
from common.mqtt import PREFIX, TOPICS, decode
from simulator.equipment import Equipment


def run(root):
    os.umask(0o077)
    port = 28884
    secret = secrets.token_hex(24)
    os.environ["REPAIR_MQTT_PASSWORD"] = secret
    password = root / "passwd"
    password.write_text("test:" + secret + "\n")
    subprocess.run(["mosquitto_passwd", "-U", str(password)], check=True)
    conf = root / "mosquitto.conf"
    conf.write_text(f"listener {port} 127.0.0.1\nallow_anonymous false\npassword_file {password}\n")

    def launch():
        server = subprocess.Popen(["mosquitto", "-c", str(conf)])
        time.sleep(.45)
        if server.poll() is not None:
            raise RuntimeError("isolated broker unavailable")
        return server

    signals, commands = SimpleQueue(), SimpleQueue()
    broker = Broker(SimpleNamespace(link=SimpleNamespace(emit=lambda x: signals.put((x,))),
                                  message=SimpleNamespace(emit=lambda *x: signals.put(x))))
    cfg = json.loads(Path("central/config.example.json").read_text(encoding="utf8"))
    cfg.update(host="127.0.0.1", port=port, username="test")
    model = Central(cfg, broker.publish, ":memory:")
    peer = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    peer.username_pw_set("test", secret)
    peer.on_message = lambda c, u, msg: commands.put(decode(msg.topic, msg.payload, "SIMULATION", msg.retain))
    peer.on_connect = lambda c, *_: c.subscribe(PREFIX + "command", 1)
    ready = SimpleQueue()
    peer.on_subscribe = lambda *_: ready.put(True)

    def wait(condition):
        deadline = time.monotonic() + 8
        while not condition():
            if time.monotonic() > deadline:
                raise TimeoutError(list(model.log))
            while not signals.empty():
                args = signals.get()
                if len(args) == 1:
                    model.link(*args)
                else:
                    model.receive(*args)
            model.tick()
            time.sleep(.02)

    def send(topic, data):
        _, qos, retain = TOPICS[topic]
        peer.publish(topic, json.dumps(data), qos, retain)

    def agv(topic, **fields):
        send(PREFIX + topic, dict(agv_id="AGV-01", execution_mode="SIMULATION",
                                  timestamp=stamp(time.time()), **fields))

    seq = 0

    def status(task=None):
        nonlocal seq
        seq += 1
        fields = dict(boot_id="bench", mode="AUTO", task_id=task, sequence=seq,
                      state="REPAIRING" if task else "IDLE", current_area=None)
        if task:
            fields["ack"] = dict(task_id=task, accepted=True, reason=None)
        agv("status", **fields)

    server = launch()
    try:
        rejected = subprocess.run(["mosquitto_pub", "-h", "127.0.0.1", "-p", str(port),
                                   "-t", "repair/equipment/fault", "-m", "{"], capture_output=True)
        assert rejected.returncode != 0
        broker.start(cfg)
        peer.connect_async("127.0.0.1", port)
        peer.loop_start()
        wait(lambda: model.connected and not ready.empty())
        ready.get()
        peer.publish("repair/equipment/fault", "{", 1)
        wait(lambda: any("Rejected" in line for line in model.log))
        devices = {}
        for target in ("EQ-02", "EQ-01"):
            eq = devices[target] = Equipment(target, "mock")
            data, event = eq.sample("FAULT", True, stamp(time.time()), {"contamination": 48})
            send(f"repair/equipment/{target}/status", data)
            send("repair/equipment/fault", event)
        wait(lambda: len(model.queue) == 2)
        agv("availability", status="online", boot_id="bench")
        status()
        for target, action in (("EQ-01", "RESET"), ("EQ-02", "CLEAN")):
            wait(lambda: not commands.empty())
            cmd = commands.get()
            assert cmd["cmd_string"] == action and cmd["equipment_id"] == target
            status(cmd["task_id"])
            agv("result", task_id=cmd["task_id"], equipment_id=target, result="SUCCESS",
                error_code=cmd["error_code"], message="mock complete")
            wait(lambda: model.stage == "VERIFYING")
            assert commands.empty()
            time.sleep(1.05)
            frame, _ = devices[target].sample("NORMAL", True, stamp(time.time()), {})
            send(f"repair/equipment/{target}/status", frame)
            wait(lambda: not commands.empty())
            verify = commands.get()
            assert verify["cmd_string"] == "VERIFY" and verify["recovered"] and verify["task_id"] == cmd["task_id"]
            status()
        wait(model.ready)
        assert [row["state"] for row in model.history()] == ["COMPLETED"] * 2
        server.terminate()
        server.wait(timeout=4)
        wait(lambda: not model.connected)
        server = launch()
        wait(lambda: model.connected and not ready.empty())
        assert not model.ready()
        agv("availability", status="online", boot_id="bench")
        status()
        wait(model.ready)
        assert model.control == "HOLD" and commands.empty()
        print("PASS authentication, invalid JSON, priority, RESET/CLEAN, VERIFY, reconnect, HOLD")
    finally:
        peer.disconnect()
        peer.loop_stop()
        broker.close()
        model.db.close()
        if server.poll() is None:
            server.terminate()
            server.wait(timeout=4)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        run(Path(folder))
