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

from central import floor
from central.mock_readings import Readings
from central.scheduler import JOG, JOINTS, stamp
from common.constants import TASKS
from common.mqtt import PREFIX, TOPICS, decode
from simulator.equipment import Equipment

COMMAND = PREFIX + "command"
RESULT = PREFIX + "result"
STAGES = ("DISPATCHED", "NAVIGATING", "DOCKING", "WORK_READY", "REPAIRING", "VERIFYING")
WAIT, TRAVEL = 3, 3.6  # Seconds at the repaired equipment, then on the way HOME.
FAULTS = dict(both=("EQ-02", "EQ-01"), reset=("EQ-01",), clean=("EQ-02",), noack=("EQ-02",),
              failed=("EQ-02",), unresolved=("EQ-02",), offline=("EQ-02",), normal=())

TURN, HOLD, REACH = 15, 2, 60  # Mock arm: degrees per second, longest single jog, joint limit. Not measured.


class Peer:
    """publish(topic, payload, qos, retain) is the only output."""

    def __init__(self, publish, utc=time.time, external=()):
        self.publish, self.utc = publish, utc
        self.boot = "mock-" + uuid4().hex[:8]
        self.devices = {key: Equipment(key, "mock-" + uuid4().hex[:8]) for key in TASKS if key not in external}
        self.external = set(external)
        self.camera = self.pct = None  # Last verdict the real EQ-02 camera confirmed.
        self.watch = False  # The EQ-02 fault is real dirt: only the camera ends it.
        self.boards = {}  # Last live state of each real board.
        self.readings = Readings()
        self.faults, self.done = set(), set()
        self.robot = True  # False while the real AGV is connected.
        self.auto = False  # Real AGV only: camera dirt is reported as a fault without a button.
        self.cleaning = False  # The real AGV has a CLEAN command and has not reported SUCCESS yet.
        self.sequence = self.index = 0
        self.command, self.issue, self.area = None, "normal", "HOME"
        self.place, self.count = (0.0, 0.0, 0.0), 0
        self.scene, self.goal, self.way = 0, "HOME", []  # Layout, where it is going and what is left of the way.
        self.arm = dict.fromkeys(JOINTS, 0.0)
        self.jog, self.jog_at, self.jog_end = None, 0, 0  # Arm command being carried out.
        self.verified = None  # When central confirmed the recovery. Only then does the robot go HOME.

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
        for target in self.external.intersection(FAULTS[name]):
            self.request(target)

    def fault(self, target):
        """Raise one fault without disturbing work on the other equipment."""
        if not self.command:
            self.issue = "normal"
        if target in self.external:
            self.request(target)
            return
        if target in self.faults:
            self.faults.discard(target)
            self.samples()
        self.faults.add(target)
        self.samples()

    def request(self, target):
        """Ask the real board to enter FAULT. Its own report, not this one, is what central shows."""
        device = Equipment(target, "mock-" + uuid4().hex[:8])
        device.sample("NORMAL", True, stamp(self.utc()), {})
        self.send("repair/equipment/fault", device.sample("FAULT", True, stamp(self.utc()), {})[1])

    def use_robot(self, mock):
        """Two robots must never answer the same command."""
        if self.robot and not mock:
            self.availability("offline")
        elif mock and not self.robot:
            self.boot, self.sequence, self.area = "mock-" + uuid4().hex[:8], 0, "HOME"
            self.place, self.count, self.goal, self.way = (0.0, 0.0, 0.0), 0, "HOME", []
        self.robot, self.command, self.verified, self.jog = mock, None, None, None
        self.auto = self.cleaning = False  # Automatic dispatch is switched on again by a person.

    def layout(self, number):
        """Another floor plan starts with the robot at HOME."""
        if self.command or number not in range(len(floor.SCENES)):
            return
        self.scene, self.goal, self.way = number, "HOME", []
        self.place, self.area, self.verified = (0.0, 0.0, 0.0), "HOME", None

    def receive(self, payload, retained=False):
        data = decode(COMMAND, payload, "SIMULATION", retained)
        self.obey(data)
        return data["cmd_string"]

    def obey(self, data):
        action = data["cmd_string"]
        if not self.robot:
            if action in ("CLEAN", "RESET", "STOP", "ABORT", "VERIFY"):
                self.cleaning = action == "CLEAN"
            return  # The real AGV carries it out.
        self.turn()
        if action in ("STOP", "ABORT"):
            self.jog = None
        if action in JOG or action == "ARM_HOME":
            # The base must stand still: not during a task, not on the way HOME.
            if not (self.command or self.verified is not None or self.way):
                self.jog, self.jog_at = action, self.utc()
                self.jog_end = self.jog_at + (HOLD if action in JOG else 60)
        elif action in ("STOP", "ABORT", "VERIFY"):
            self.command = None
            self.verified = self.utc() if action == "VERIFY" and data["recovered"] else None
        elif action in ("RESET", "CLEAN") and data["task_id"] not in self.done:
            self.done.add(data["task_id"])
            self.command, self.index, self.verified, self.jog = data, 0, None, None

    def turn(self):
        """Bring the mock arm up to this moment. A jog also ends by itself, in case STOP is lost."""
        if not self.jog:
            return
        now = self.utc()
        step = TURN * max(0, min(now, self.jog_end)-self.jog_at)
        self.jog_at = now
        if self.jog in JOG:
            joint, sign = JOG[self.jog]
            self.arm[joint] = max(-REACH, min(REACH, self.arm[joint]+sign*step))
        else:
            self.arm = {k: max(0, abs(v)-step) * (1 if v > 0 else -1) for k, v in self.arm.items()}
        if now >= self.jog_end or self.jog == "ARM_HOME" and not any(self.arm.values()):
            self.jog = None

    def go_home(self):
        """Returns the state to report. Central dispatches only on IDLE, so never while moving."""
        rested = self.utc()-self.verified
        if rested < WAIT:
            return "IDLE"
        if rested < WAIT+TRAVEL or self.goal == "HOME" and self.way:
            self.area = None
            return "NAVIGATING"
        self.area, self.verified = "HOME", None
        return "IDLE"

    def observe(self, topic, payload, retained=False):
        """The mock robot cannot press a real button, so it watches the board instead."""
        data = decode(topic, payload, "SIMULATION", retained)
        if topic == RESULT:
            if not retained and data["equipment_id"] == "EQ-02":
                self.cleaning = False
            return
        if not retained and data["equipment_id"] in self.external and data["sensor_valid"]:
            self.boards[data["equipment_id"]] = data["status"]

    def follow(self):
        """EQ-02 follows the real camera. Dirt seen again during a task waits for the end of that task.

        A picture alone starts the real AGV only while automatic dispatch is on. Otherwise a person presses the
        fault button. A clean look halfway through its cleaning does not end the fault: more dirt may follow.
        """
        if self.camera == "FAULT":
            if "EQ-02" in self.faults:
                self.watch = True
            elif (self.robot or self.auto) and (not self.command or self.command["equipment_id"] != "EQ-02"):
                if not self.command:
                    self.issue = "normal"
                self.faults.add("EQ-02")
                self.watch = True
        elif self.watch and not self.cleaning:
            self.faults.discard("EQ-02")
            self.watch = False

    def samples(self):
        for target, device in self.devices.items():
            fault = target in self.faults
            values = self.readings.sample(target, fault)
            if target == "EQ-02" and self.pct is not None and (self.watch or not fault):
                values["contamination"] = self.pct
            frame, event = device.sample("FAULT" if fault else "NORMAL", True, stamp(self.utc()), values)
            self.send("repair/equipment/" + target + "/status", frame)
            if event:
                self.send("repair/equipment/fault", event)

    def move(self, seconds):
        """Made-up positions of the mock robot, so that the map can be tried without the real one."""
        if not self.robot or self.issue == "offline" and self.done:
            return
        going = self.command and self.index >= 2 or self.command and self.goal == self.command["equipment_id"]
        if going or self.verified is None or self.utc()-self.verified >= WAIT:
            goal = self.command["equipment_id"] if going else "HOME"
            if going or self.area in (None, "HOME"):
                if goal != self.goal:
                    self.goal = goal
                    self.way = list(floor.route(self.scene, (round(self.place[0]), round(self.place[1])), goal) or ())
                self.place = floor.drive(self.place, self.way, 45*seconds, floor.facing(self.scene, self.goal))
        self.turn()
        self.count += 1
        x, y, heading = self.place
        self.agv("telemetry", boot_id=self.boot, sequence=self.count, sensor_valid=True,
                 sensor_data=dict(x_cm=round(x, 1), y_cm=round(y, 1), heading_deg=heading,
                                  arm_deg={k: round(v, 1) for k, v in self.arm.items()}))

    def step(self):
        self.follow()
        self.samples()
        if not self.robot:
            return
        self.turn()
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
        if (cmd and self.index == 5 and cmd["equipment_id"] in self.external
                and self.boards.get(cmd["equipment_id"]) != "NORMAL"):
            self.index = 4  # Keep working until the real button has been pressed.
        if cmd and self.index == 5 and cmd["equipment_id"] == "EQ-02" and self.watch and self.issue != "failed":
            self.index = 4  # Keep working until the camera confirms a clean window.
        if cmd and self.index == 2 and self.goal == cmd["equipment_id"] and len(self.way) > 1:
            self.index = 1  # Still on the way: docking starts in front of the machine.
        status = dict(boot_id=self.boot, sequence=self.sequence, mode="AUTO", state="IDLE", task_id=None)
        if cmd:
            if self.index >= 2:
                self.area = cmd["equipment_id"]
            status.update(task_id=cmd["task_id"], state=STAGES[min(self.index, 5)])
            if self.index == 0 and self.issue != "noack":
                status["ack"] = dict(task_id=cmd["task_id"], accepted=True, reason=None)
        elif self.verified is not None:
            status["state"] = self.go_home()
        elif self.jog:
            status.update(mode="MANUAL", state="REPAIRING")  # Not IDLE, so central sends no base move.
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
    parser.add_argument("--external", nargs="*", default=[], choices=list(TASKS), help="equipment with a real device")
    parser.add_argument("--child", action="store_true", help="stop when standard input closes")
    args = parser.parse_args()
    inbox, names = SimpleQueue(), SimpleQueue()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    peer = Peer(client.publish, external=args.external)
    client.will_set(PREFIX + "availability", json.dumps(dict(
        agv_id="AGV-01", execution_mode="SIMULATION", timestamp=stamp(time.time()),
        boot_id=peer.boot, status="offline")), 1, True)
    boards = ["repair/equipment/" + target + "/status" for target in args.external]
    client.on_connect = lambda c, *_: c.subscribe([(topic, 1) for topic in [COMMAND, RESULT] + boards])
    client.on_message = lambda c, u, m: inbox.put((m.topic, m.payload, m.retain))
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
    moved = started
    pulse, begin = started, None if args.child else started + 4
    try:
        while args.seconds is None or time.monotonic() - started < args.seconds:
            try:
                topic, payload, retained = inbox.get(timeout=.05)
                if topic == COMMAND:
                    print("command", peer.receive(payload, retained), flush=True)
                else:
                    peer.observe(topic, payload, retained)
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
                elif name.startswith(("camera FAULT ", "camera NORMAL ")):
                    _, peer.camera, pct = name.split()
                    peer.pct = float(pct)
                    print(name, flush=True)
                elif name.startswith("scene ") and name[6:].isdigit():
                    peer.layout(int(name[6:]))
                    print(name, flush=True)
                elif name in ("auto on", "auto off"):
                    peer.auto = name == "auto on" and not peer.robot
                    print(name, flush=True)
                elif name in ("agv mock", "agv real"):
                    peer.use_robot(name == "agv mock")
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
            if now >= moved + .5 and client.is_connected():
                peer.move(min(1, now-moved))
                moved = now
    except KeyboardInterrupt:
        pass
    finally:
        if peer.robot:
            peer.availability("offline")
        time.sleep(.3)
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":
    main()
