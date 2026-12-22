"""Check the SSH forwards to the lab Pi. Only publishes non-retained SIMULATION telemetry."""
from datetime import datetime, timezone
import json
from queue import SimpleQueue
import time
from urllib.request import urlopen
from uuid import uuid4
import paho.mqtt.client as mqtt
from common.mqtt import PREFIX, TOPICS, decode


def check():
    received, subscribed = SimpleQueue(), SimpleQueue()
    topic = PREFIX + "telemetry"
    _, qos, retain = TOPICS[topic]
    token = uuid4().hex
    peer = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    peer.on_subscribe = lambda *_: subscribed.put(True)
    peer.on_message = lambda c, u, m: received.put(m.payload)
    peer.connect("127.0.0.1", 18885, 15)
    peer.loop_start()
    try:
        peer.subscribe(topic, qos)
        subscribed.get(timeout=4)
        payload = dict(agv_id="AGV-01", execution_mode="SIMULATION", boot_id=token,
                       timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       sequence=1, sensor_valid=False, sensor_data={})
        peer.publish(topic, json.dumps(payload), qos, retain)
        limit = time.monotonic() + 4
        while time.monotonic() < limit:
            if decode(topic, received.get(timeout=4), "SIMULATION") == payload:
                print("PASS PC -> Pi Mosquitto -> PC telemetry")
                break
        else:
            raise TimeoutError("No matching telemetry")
    finally:
        peer.disconnect()
        peer.loop_stop()
    with urlopen("http://127.0.0.1:18765/status.json", timeout=5) as result:
        data = json.load(result)
    assert data["mode"] == "SIMULATION" and set(data["equipment"]) == {"EQ-01", "EQ-02"}
    print("PASS PC -> Pi read-only web", data["source"], ascii(data["stage"]))


if __name__ == "__main__":
    check()
