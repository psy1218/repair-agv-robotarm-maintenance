"""Isolated TCP smoke test. Run from repo root with amqtt 0.12.2 and paho 2."""
import asyncio
import json
import time
from pathlib import Path
from queue import SimpleQueue
from types import SimpleNamespace

from amqtt.broker import Broker as Server
import paho.mqtt.client as mqtt

from central.mqtt_client import Broker
from central.scheduler import Central, stamp
from common.mqtt import PREFIX, decode
from simulator.equipment import Equipment


async def run():
    host, port = "127.0.0.1", 28883
    server = Server({"listeners": {"default": {"type": "tcp", "bind": f"{host}:{port}"}},
                     "plugins": {"amqtt.plugins.authentication.AnonymousAuthPlugin":
                                 {"allow_anonymous": True}}})
    await server.start()
    events, commands = SimpleQueue(), SimpleQueue()
    signals = SimpleNamespace(link=SimpleNamespace(emit=lambda state: events.put((state,))),
                              message=SimpleNamespace(emit=lambda *args: events.put(args)))
    broker = Broker(signals)
    cfg = json.loads(Path("central/config.example.json").read_text(encoding="utf8"))
    model = Central(cfg, broker.publish, ":memory:")
    peer = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    peer.on_message = lambda c, u, m: commands.put(m)
    peer.on_connect = lambda c, *_: c.subscribe(PREFIX + "command", 1)
    subscribed = SimpleQueue()
    peer.on_subscribe = lambda *_: subscribed.put(True)

    async def wait_for(predicate):
        async with asyncio.timeout(6):
            while not predicate():
                await asyncio.sleep(.02)
                while not events.empty():
                    args = events.get()
                    if len(args) == 1:
                        model.link(*args)
                    else:
                        model.receive(*args)
                model.tick()

    try:
        broker.start(dict(cfg, host=host, port=port))
        peer.connect_async(host, port)
        peer.loop_start()
        await wait_for(lambda: model.connected and not subscribed.empty())
        now = stamp(time.time())
        base = dict(timestamp=now, agv_id="AGV-01", boot_id="test", execution_mode="SIMULATION")
        idle = dict(base, state="IDLE", task_id=None, mode="AUTO", sequence=1, current_area=None)
        fault = Equipment("EQ-02", "esp").sample("FAULT", True, now, {})[1]
        for topic, frame in [(PREFIX + "availability", dict(base, status="online")),
                             (PREFIX + "status", idle), ("repair/equipment/fault", fault)]:
            peer.publish(topic, json.dumps(frame), qos=1)
        await wait_for(lambda: not commands.empty())
        msg = commands.get()
        task = decode(msg.topic, msg.payload, "SIMULATION", msg.retain)
        if msg.qos != 1 or task["cmd_string"] != "CLEAN" or task["event_id"] != fault["event_id"]:
            raise AssertionError(task)
        print("PASS TCP loopback SUBACK -> online/IDLE -> E202 -> CLEAN QoS1")
    finally:
        peer.disconnect()
        await asyncio.to_thread(peer.loop_stop)
        await asyncio.to_thread(broker.close)
        model.db.close()
        await server.shutdown()


if __name__ == "__main__":
    asyncio.run(run())
