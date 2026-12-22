"""Mock EQ-01, EQ-02 and AGV-01 over a real broker. SIMULATION only, no device drivers.

Loopback brokers only: run it on the central Pi, or on a PC through an SSH forward.
Type a scenario name and Enter while it runs. Ctrl+C publishes AGV offline and exits.
"""
import argparse
import json
from queue import Empty, SimpleQueue
import sys
from threading import Thread
import time
from uuid import uuid4

from central.mock_readings import Readings
from central.scheduler import stamp
from common.constants import TASKS
from common.mqtt import PREFIX, TOPICS, decode
from simulator.equipment import Equipment

COMMAND = PREFIX + "command"
STAGES = ("DISPATCHED", "NAVIGATING", "DOCKING", "WORK_READY", "REPAIRING", "VERIFYING")
FAULTS = dict(both=("EQ-02", "EQ-01"), reset=("EQ-01",), clean=("EQ-02",), noack=("EQ-02",),
              failed=("EQ-02",), unresolved=("EQ-02",), offline=("EQ-02",), normal=())


class Peer:
    """publish(topic, payload, qos, retain) is the only output."""

    def __init__(self, publish, utc=time.time):
        self.publish, self.utc = publish, utc
        self.boot = "mock-" + uuid4().hex[:8]
        self.devices = {key: Equipment(key, "mock-" + uuid4().hex[:8]) for key in TASKS}
        self.readings = Readings()
        self.faults, self.done = set(), set()
        self.sequence = self.index = 0
        self.command, self.issue, self.area = None, "normal", "HOME"

    def send(self, topic, data):
        _, qos, retain = TOPICS[topic]
        self.publish(topic, json.dumps(data), qos, retain)

    def agv(self, suffix, **fields):
        self.send(PREFIX + suffix, dict(agv_id="AGV-01", execution_mode="SIMULATION",
                                        timestamp=stamp(self.utc()), **fields))

    def availability(self, status):
        self.agv("availability", boot_id=self.boot, status=status)

    def scenario(self, name):
        """Faults only start from NORMAL, so the previous scenario is cleared first."""
        self.issue, self.command = name, None
        self.faults.clear()
        self.samples()
        self.faults.update(FAULTS[name])
        self.samples()

    def fault(self, target):
        """Raise one fault without disturbing work on the other equipment."""
        if not self.command:
            self.issue = "normal"
        if target in self.faults:
            self.faults.discard(target)
            self.samples()
        self.faults.add(target)
        self.samples()

    def receive(self, payload, retained=False):
        data = decode(COMMAND, payload, "SIMULATION", retained)
        action = data["cmd_string"]
        if action in ("STOP", "ABORT", "VERIFY"):
            self.command = None
        elif action in ("RESET", "CLEAN") and data["task_id"] not in self.done:
            self.done.add(data["task_id"])
            self.command, self.index = data, 0
        return action

    def samples(self):
        for target, device in self.devices.items():
            fault = target in self.faults
            values = self.readings.sample(target, fault)
            frame, event = device.sample("FAULT" if fault else "NORMAL", True, stamp(self.utc()), values)
            self.send("repair/equipment/" + target + "/status", frame)
            if event:
                self.send("repair/equipment/fault", event)

    def step(self):
        self.samples()
        cmd = self.command
        if self.issue == "offline" and cmd and self.index == 2:
            self.availability("offline")
            self.command = None
            return
        if self.issue == "offline" and self.done and not cmd:
            return
        # Repeated so that a restarted central sees a live online message.
        self.availability("online")
        self.sequence += 1
        status = dict(boot_id=self.boot, sequence=self.sequence, mode="AUTO", state="IDLE", task_id=None)
        if cmd:
            if self.index >= 2:
                self.area = cmd["equipment_id"]
            status.update(task_id=cmd["task_id"], state=STAGES[min(self.index, 5)])
            if self.index == 0 and self.issue != "noack":
                status["ack"] = dict(task_id=cmd["task_id"], accepted=True, reason=None)
        self.agv("status", current_area=self.area, **status)
        if not cmd or self.issue == "noack":
            return
        if self.index == 5:
            failed = self.issue == "failed"
            self.agv("result", task_id=cmd["task_id"], equipment_id=cmd["equipment_id"],
                     error_code=cmd["error_code"], result="FAILED" if failed else "SUCCESS",
                     message="Mock task failed" if failed else "Mock motion")
            if failed:
                self.command = None
            elif self.issue != "unresolved":
                self.faults.discard(cmd["equipment_id"])
        self.index += 1


def main():
    import paho.mqtt.client as mqtt
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", nargs="?", default="normal", choices=sorted(FAULTS))
    parser.add_argument("--port", type=int, default=1883, help="loopback broker or SSH forward")
    parser.add_argument("--seconds", type=float, help="stop automatically")
    parser.add_argument("--child", action="store_true", help="stop when standard input closes")
    args = parser.parse_args()
    inbox, names = SimpleQueue(), SimpleQueue()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    peer = Peer(client.publish)
    client.will_set(PREFIX + "availability", json.dumps(dict(
        agv_id="AGV-01", execution_mode="SIMULATION", timestamp=stamp(time.time()),
        boot_id=peer.boot, status="offline")), 1, True)
    client.on_connect = lambda c, *_: c.subscribe(COMMAND, 1)
    client.on_message = lambda c, u, m: inbox.put((m.payload, m.retain))
    client.reconnect_delay_set(1, 5)
    client.connect_async("127.0.0.1", args.port, 15)
    client.loop_start()

    def read():
        for line in sys.stdin:
            names.put(line.strip())
        if args.child:
            names.put(None)

    Thread(target=read, daemon=True).start()
    print("MOCK peer", peer.boot, "| scenarios:", " ".join(sorted(FAULTS)), flush=True)
    started = time.monotonic()
    pulse, begin = started, None if args.child else started + 4
    try:
        while args.seconds is None or time.monotonic() - started < args.seconds:
            try:
                action = peer.receive(*inbox.get(timeout=.05))
                print("command", action, flush=True)
            except Empty:
                pass
            except ValueError as exc:
                print("rejected", exc, flush=True)
            now = time.monotonic()
            if begin and now >= begin:
                begin = None
                names.put(args.scenario)
            while not names.empty():
                name = names.get()
                if name is None:
                    return
                if name.startswith("fault ") and name[6:] in TASKS:
                    peer.fault(name[6:])
                    print(name, flush=True)
                elif name in FAULTS:
                    peer.done.clear()
                    peer.scenario(name)
                    print("scenario", name, flush=True)
                elif name:
                    print("unknown scenario", name, flush=True)
            # Nothing is queued while offline, so no stale samples arrive later.
            if now >= pulse and client.is_connected():
                pulse = now + 1.2
                peer.step()
    except KeyboardInterrupt:
        pass
    finally:
        peer.availability("offline")
        time.sleep(.3)
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":
    main()
