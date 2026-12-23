import json
from pathlib import Path
import unittest

from central.mock_peer import COMMAND, Peer
from central.scheduler import Central, stamp
from central.touch import homing
from simulator.agv_simulator import Clock


class MockPeerTest(unittest.TestCase):
    """The peer and the controller exchange real wire payloads, without a broker."""

    def setUp(self):
        self.clock = Clock()
        utc = lambda: 1_800_000_000 + self.clock()
        cfg = json.loads(Path("central/config.example.json").read_text(encoding="utf8"))
        cfg["external"] = []
        self.actions = []
        self.m = Central(cfg, self.command, ":memory:", utc, self.clock)
        self.addCleanup(self.m.db.close)
        self.peer = Peer(lambda topic, data, qos, retain: self.m.receive(topic, data.encode()), utc)
        self.m.link(True)
        self.step()

    def place(self, boot, number, x, y, valid=True, **extra):
        data = dict(agv_id="AGV-01", execution_mode="SIMULATION", timestamp=stamp(self.peer.utc()), boot_id=boot,
                    sequence=number, sensor_valid=valid, sensor_data=dict(x_cm=x, y_cm=y, **extra))
        self.m.receive("repair/agv/AGV-01/telemetry", json.dumps(data).encode())
        return self.m.position()

    def test_manual_arm(self):
        self.assertFalse(self.m.move("ARM_LEFT"))  # Manual mode first.
        self.assertTrue(self.m.select("MANUAL"))
        pairs = dict(ARM_LEFT=("base", 1), ARM_RIGHT=("base", -1), ARM_UP=("shoulder", 1), ARM_DOWN=("shoulder", -1),
                     ARM_FORWARD=("elbow", 1), ARM_BACKWARD=("elbow", -1), GRIP_OPEN=("gripper", 1),
                     GRIP_CLOSE=("gripper", -1))
        for command, (joint, sign) in pairs.items():
            before = dict(self.peer.arm)
            self.assertTrue(self.m.move(command))
            self.clock.advance(.4)  # A short tap still counts.
            self.m.stop()
            self.assertAlmostEqual(self.peer.arm[joint]-before[joint], sign*6, 3)
            self.clock.advance(1)
            self.peer.move(.5)
            self.assertEqual({k for k in before if abs(self.m.angles()[k]-before[k]) > .1}, {joint})
            self.step()
        self.assertTrue(self.m.move("ARM_UP"))
        self.peer.step()
        self.assertEqual((self.m.agv["mode"], self.m.agv["state"], self.m.ready()), ("MANUAL", "REPAIRING", False))
        self.assertFalse(self.m.move("FORWARD"))  # The base waits for the arm.
        self.step(5)  # STOP was lost: the arm still ends after two seconds.
        self.assertAlmostEqual(self.peer.arm["shoulder"], 30, 3)
        self.assertTrue(self.m.move("ARM_HOME"))
        self.step(3)
        self.assertEqual(set(self.peer.arm.values()), {0})
        self.assertTrue(self.m.ready())
        self.assertEqual(self.peer.place, (0, 0, 0))

    def test_arm_waits_for_the_base(self):
        self.peer.fault("EQ-02")
        self.step(3)
        self.assertTrue(self.m.active)
        self.assertFalse(self.m.move("ARM_UP"))
        self.peer.obey(dict(cmd_string="ARM_UP"))
        self.assertIsNone(self.peer.jog)

    def test_reported_arm(self):
        good = dict(base=1, shoulder=2, elbow=3, gripper=4)
        self.assertEqual(self.place("agv-1", 1, 5, 5, arm_deg=dict(good, base="x"))["x"], 5)
        self.assertIsNone(self.m.angles())
        self.place("agv-1", 2, 6, 5, arm_deg=good)
        self.assertEqual(self.m.angles(), good)
        self.clock.advance(4)
        self.assertIsNone(self.m.angles())

    def test_reported_positions(self):
        self.peer.move(.5)
        self.assertTrue(self.m.position()["mock"])
        before = (self.m.boot, self.m.agv, self.m.control)
        self.assertEqual(self.place("agv-1", 1, 10, -4.5, heading_deg=30)["y"], -4.5)
        self.peer.move(.5)  # The real vehicle wins while it reports.
        self.assertEqual((self.m.position()["x"], self.m.position()["mock"]), (10, False))
        self.assertEqual(self.place("agv-1", 1, 99, 0)["x"], 10)  # Repeated message.
        for bad in ("12", None, float("nan"), True, 5000):
            self.assertEqual(self.place("agv-1", 2, bad, 0)["x"], 10)
        self.assertLess(sum("Rejected" in line for line in self.m.log), 4)
        self.assertIsNone(self.place("agv-1", 3, 0, 0, heading_deg=None)["heading"])
        self.assertIsNone(self.place("agv-1", 4, 0, 0, valid=False))  # The vehicle says it is lost.
        self.place("agv-1", 5, 1, 1)
        self.clock.advance(4)
        self.assertIsNone(self.m.position())
        self.assertEqual((self.m.boot, self.m.agv, self.m.control), before)  # Display only.
        self.place("agv-1", 6, 2, 2)
        self.m.link(False)
        self.assertIsNone(self.m.position())

    def test_mock_robot_drives_every_layout(self):
        from central import floor
        for number, scene in enumerate(floor.SCENES):
            self.assertTrue(self.m.choose_scene(number))
            self.peer.layout(number)
            for target in scene["goals"]:
                self.peer.fault(target)
            seen, docked = [], {}
            for _ in range(60):
                self.step()
                for _ in range(2):
                    self.peer.move(.6)
                    p = self.m.position()
                    seen.append((p["x"], p["y"]))
                self.assertGreater(floor.room(*seen[-1], floor.solids(number)), 24)
                if self.m.active and self.m.stage == "REPAIRING":
                    docked[self.m.active["equipment_id"]] = seen[-1]
            self.assertEqual(docked, {key: floor.stop(number, key) for key in scene["goals"]})
            self.assertEqual((seen[-1], self.m.moving(), self.m.control), ((0, 0), False, "AUTO"))
        self.assertEqual({state for _, state in self.states()}, {"COMPLETED"})

    def test_places_agreed_with_the_driver(self):
        from central import floor
        agreed = ((((100, 0), (73, 0), 0), ((100, -100), (73, -100), 0)),
                  (((130, 0), (103, 0), 0), ((0, 80), (27, 80), 180)))
        self.assertEqual([s["number"] for s in floor.SCENES], [1, 2])
        for number, places in enumerate(agreed):
            for target, place in zip(("EQ-01", "EQ-02"), places):
                self.assertEqual((floor.SCENES[number]["fronts"][target], floor.stop(number, target),
                                  floor.facing(number, target)), place)
        for number, target in ((n, t) for n in range(2) for t in ("EQ-01", "EQ-02")):
            heading = floor.facing(number, target)
            self.assertTrue(number == self.m.scene or self.m.choose_scene(number))
            self.peer.layout(number)
            self.peer.fault(target)
            seen = []
            for _ in range(40):
                self.step()
                self.peer.move(1.2)
                self.assertGreater(floor.room(*self.peer.place[:2], floor.solids(number)), 24)
                if self.m.active and self.m.stage == "REPAIRING":
                    seen.append(self.peer.place)
            self.assertEqual(seen[-1], (*floor.stop(number, target), heading))
            self.assertEqual(self.peer.place, (0, 0, 0))

    def test_layout_stays_while_working(self):
        self.peer.fault("EQ-02")
        self.step(2)
        self.assertFalse(self.m.choose_scene(1))
        self.assertFalse(self.m.choose_scene(2))
        self.assertEqual(self.m.scene, 0)

    def test_every_route_keeps_clear(self):
        from central import floor
        for number in range(2):
            for start in ("HOME", "EQ-01", "EQ-02"):
                for goal in {"HOME", "EQ-01", "EQ-02"}-{start}:
                    way = floor.route(number, start, goal)
                    self.assertEqual((way[0], way[-1]), (floor.stop(number, start), floor.stop(number, goal)))
                    for a, b in zip(way[1:-2], way[2:-1]):
                        self.assertTrue(floor.clear(a, b, floor.solids(number)))
        self.assertEqual([len(floor.solids(number)) for number in range(2)], [4, 4])
        # From machine 1 to 2 the agreed way goes between machines 3 and 4 and around the outside of 3.
        x, y = floor.SCENES[1]["others"]["3"]
        way = floor.route(1, "EQ-01", "EQ-02")
        self.assertTrue(all(a > x+floor.DEEP or b > y+floor.WIDE/2 for a, b in way))
        self.assertTrue(all(floor.clear(a, b, floor.solids(1)) for a, b in zip(way, way[1:-1])))

    def test_real_eq01_beside_mock_agv(self):
        """Frames as the ESP32 sends them. Only its own NORMAL finishes the RESET task."""
        self.m.cfg["external"] = ["EQ-01"]
        sent = []
        self.peer = Peer(lambda topic, data, qos, retain: (sent.append(topic), self.m.receive(topic, data.encode())),
                         self.peer.utc, ["EQ-01"])
        number = [0]

        def board(state, event=None, kind="status"):
            number[0] += kind == "status"
            data = dict(equipment_id="EQ-01", boot_id="esp", sequence=number[0], timestamp=stamp(self.peer.utc()),
                        execution_mode="SIMULATION", status=state, sensor_valid=True,
                        sensor_data=dict(trip=int(state == "FAULT"), reset=0))
            if event:
                data.update(event_id=event, error_code="E201")
            if kind == "fault":
                data["priority"] = 1
            topic = "repair/equipment/" + ("fault" if kind == "fault" else "EQ-01/status")
            self.m.receive(topic, json.dumps(data).encode())
            if kind == "status":
                self.peer.observe(topic, json.dumps(data).encode())

        self.step(2)
        board("NORMAL")
        board("FAULT", "EQ-01-esp-9")
        board("FAULT", "EQ-01-esp-9", "fault")
        for _ in range(30):
            self.step()
            board("FAULT", "EQ-01-esp-9")
        # Nobody pressed the button for 36 s: still working, not verifying.
        self.assertEqual((self.m.active["equipment_id"], self.m.stage), ("EQ-01", "REPAIRING"))
        self.clock.advance(1.2)
        board("NORMAL")
        self.assertEqual(self.m.stage, "REPAIRING")
        self.step(2)
        self.assertEqual(self.m.stage, "VERIFYING")
        self.clock.advance(1.2)
        board("NORMAL")
        done = self.m.history()[0]
        self.assertEqual(done["state"], "COMPLETED")
        # The board never reported the button in this run, so that proof stays missing.
        self.assertEqual(set(done["proof"]), {"fault", "work", "mock_agv", "normal"})
        self.assertTrue(done["proof"]["fault"] < done["proof"]["work"] < done["proof"]["normal"])
        self.assertNotIn("repair/equipment/EQ-01/status", sent)
        # The LCD button only asks. Central keeps showing the board until the board itself reports.
        self.step(3)
        for ask in (lambda: self.peer.fault("EQ-01"), lambda: self.peer.scenario("both")):
            sent.clear()
            ask()
            self.assertIn("repair/equipment/fault", sent)
            self.assertNotIn("repair/equipment/EQ-01/status", sent)
            self.assertEqual((self.m.equipment["EQ-01"]["boot_id"], self.m.equipment["EQ-01"]["status"]),
                             ("esp", "NORMAL"))
            self.assertNotIn("EQ-01", [t["equipment_id"] for t in self.m.queue])
        self.clock.advance(1.2)
        board("FAULT", "EQ-01-esp-20")
        board("FAULT", "EQ-01-esp-20", "fault")
        self.assertEqual(self.m.equipment["EQ-01"]["status"], "FAULT")
        self.assertIn("EQ-01", [t["equipment_id"] for t in self.m.queue])

    def test_camera_dispatches_and_ends_the_cleaning(self):
        self.step(2)
        self.peer.camera, self.peer.pct = "NORMAL", .2
        self.step(3)
        self.assertEqual((self.m.history(), self.m.equipment["EQ-02"]["sensor_data"]["contamination"]), ([], .2))
        self.peer.camera, self.peer.pct = "FAULT", 4.6
        self.step(30)
        self.assertEqual((self.m.active["equipment_id"], self.m.stage), ("EQ-02", "REPAIRING"))
        self.assertEqual(self.m.equipment["EQ-02"]["sensor_data"]["contamination"], 4.6)
        self.peer.camera, self.peer.pct = "NORMAL", .3
        self.step()
        self.peer.camera, self.peer.pct = "FAULT", 3.0  # Dirty again before the end: a second task, not a conflict.
        self.step(4)
        self.assertEqual(self.states()[-1], ("EQ-02", "COMPLETED"))
        self.step(12)
        self.assertEqual((len(self.states()), self.m.control, self.m.stage), (2, "AUTO", "REPAIRING"))
        self.peer.camera = "NORMAL"
        self.step(5)
        self.assertEqual(self.states(), [("EQ-02", "COMPLETED")]*2)
        self.peer.fault("EQ-02")  # The mock button still works beside a clean camera.
        self.step(12)
        self.assertEqual(self.states(), [("EQ-02", "COMPLETED")]*3)
        self.peer.use_robot(False)
        self.peer.camera = "FAULT"
        self.step(5)
        self.assertEqual(self.m.equipment["EQ-02"]["status"], "NORMAL")  # A picture never starts the real AGV.
        self.peer.fault("EQ-02")
        self.step()
        self.assertEqual(self.m.equipment["EQ-02"]["status"], "FAULT")
        self.peer.camera = "NORMAL"
        self.step()
        self.assertEqual(self.m.equipment["EQ-02"]["status"], "NORMAL")

    def test_real_agv_replaces_the_mock(self):
        sent = []
        forward = self.peer.publish
        self.peer.publish = lambda topic, *rest: (sent.append(topic), forward(topic, *rest))
        self.step(2)
        self.assertTrue(self.m.ready())
        self.peer.use_robot(False)
        self.assertFalse(self.m.ready())  # The mock robot said goodbye.
        sent.clear()
        self.peer.fault("EQ-02")
        self.step(3)
        self.assertFalse([topic for topic in sent if "/agv/" in topic])
        self.peer.use_robot(True)
        self.step(2)
        self.assertIsNotNone(self.m.boot)

    def command(self, topic, payload, qos, retain):
        self.assertEqual(topic, COMMAND)
        data = json.loads(payload)
        self.actions.append(data["cmd_string"])
        self.peer.obey(data)
        return True

    def step(self, count=1):
        for _ in range(count):
            self.clock.advance(1.2)
            self.peer.step()
            self.m.tick()

    def states(self):
        return [(r["target"], r["state"]) for r in self.m.history()]

    def test_simultaneous_faults(self):
        self.peer.scenario("both")
        self.step(20)
        self.assertEqual(self.actions, ["RESET", "VERIFY", "CLEAN", "VERIFY"])
        self.assertEqual({s for _, s in self.states()}, {"COMPLETED"})
        self.assertEqual(self.m.control, "AUTO")

    def test_failures_hold(self):
        for name, state in (("noack", "FAILED"), ("failed", "FAILED"),
                            ("unresolved", "FAILED"), ("offline", "ABORTED")):
            with self.subTest(name):
                self.setUp()
                self.peer.scenario(name)
                self.step(20)
                self.assertEqual(self.states(), [("EQ-02", state)])
                self.assertEqual(self.m.control, "HOLD")

    def test_second_fault_during_work(self):
        self.peer.fault("EQ-01")
        self.step(3)
        self.peer.fault("EQ-02")
        self.step(18)
        self.assertEqual(self.actions, ["RESET", "VERIFY", "CLEAN", "VERIFY"])
        self.assertEqual({s for _, s in self.states()}, {"COMPLETED"})
        self.peer.scenario("unresolved")
        self.step(20)
        self.m.select("AUTO")
        self.peer.fault("EQ-02")
        self.step(9)
        self.assertEqual(self.states()[0], ("EQ-02", "COMPLETED"))

    def until(self, check, limit=30):
        for _ in range(limit):
            if check():
                return
            self.step()
        self.fail("never happened")

    def test_returns_home_after_recovery(self):
        self.peer.scenario("clean")
        self.until(lambda: "VERIFY" in self.actions)
        seen = []
        for _ in range(8):
            self.step()
            seen.append((self.m.agv["state"], self.m.agv["current_area"], homing(self.m), self.m.ready()))
        steps = [now for i, now in enumerate(seen) if not i or now != seen[i-1]]
        self.assertEqual(steps, [("IDLE", "EQ-02", False, True), ("NAVIGATING", None, True, False),
                                 ("IDLE", "HOME", False, True)])
        self.assertEqual((self.m.control, self.actions), ("AUTO", ["CLEAN", "VERIFY"]))

    def test_fault_while_waiting_skips_home(self):
        self.peer.scenario("clean")
        self.until(lambda: "VERIFY" in self.actions)
        self.step()
        self.peer.fault("EQ-01")
        areas = set()
        for _ in range(4):
            self.step()
            areas.add(self.m.agv["current_area"])
        self.assertEqual(areas, {"EQ-02", "EQ-01"})
        self.assertEqual(self.m.active["equipment_id"], "EQ-01")

    def test_fault_during_return_waits_for_home(self):
        self.peer.scenario("clean")
        self.until(lambda: homing(self.m))
        self.peer.fault("EQ-01")
        self.assertIsNone(self.m.active)
        self.until(lambda: self.m.active)
        self.assertEqual(self.m.agv["current_area"], "HOME")
        self.until(lambda: self.actions.count("VERIFY") == 2)
        self.assertEqual({s for _, s in self.states()}, {"COMPLETED"})

    def test_stop_during_return_stays(self):
        self.peer.scenario("clean")
        self.until(lambda: homing(self.m))
        self.m.stop()
        self.step(8)
        self.assertEqual((self.m.agv["state"], self.m.agv["current_area"], self.m.control), ("IDLE", None, "HOLD"))
        self.m.select("AUTO")
        self.peer.fault("EQ-02")
        self.until(lambda: self.actions.count("VERIFY") == 2)
        self.assertEqual(self.states()[0], ("EQ-02", "COMPLETED"))

    def slow_agv(self, work, blocked, clean=True):
        """A real, slow AGV cleans EQ-02 and then hides the window for a while. Returns the final state."""
        self.peer.use_robot(False)
        self.number = 0

        def report(suffix, **fields):
            data = dict(agv_id="AGV-01", execution_mode="SIMULATION", timestamp=stamp(self.peer.utc()), **fields)
            self.m.receive("repair/agv/AGV-01/" + suffix, json.dumps(data).encode())
            if suffix == "result":
                self.peer.observe("repair/agv/AGV-01/result", json.dumps(data).encode())

        def status(state, task=None, **more):
            self.number += 1
            report("status", boot_id="agv-1", sequence=self.number, mode="AUTO", state=state, task_id=task,
                   current_area="HOME", **more)

        def wait(seconds, state, task):
            for _ in range(int(seconds/3)):
                self.clock.advance(3)
                self.peer.step()
                status(state, task)
                self.m.tick()
        self.clock.advance(1)
        report("availability", boot_id="agv-1", status="online")
        status("IDLE")
        self.peer.camera = "FAULT"
        self.peer.fault("EQ-02")
        self.peer.step()
        self.m.tick()
        job = self.m.active
        task = job["task_id"]
        self.clock.advance(1)
        status("DISPATCHED", task, ack=dict(task_id=task, accepted=True, reason=None))
        wait(work, "REPAIRING", task)
        if self.m.active:
            report("result", task_id=task, equipment_id="EQ-02", error_code="E202", result="SUCCESS", message="done")
            wait(blocked, "VERIFYING", task)
            if clean:
                self.peer.camera = "NORMAL"
            wait(6, "VERIFYING", task)
        return self.states()[0][1]

    def test_slow_real_agv_may_take_its_time(self):
        self.assertEqual(self.slow_agv(3540, 3000), "COMPLETED")
        self.assertEqual(self.m.stats()["done"], 1)

    def test_real_agv_that_never_finishes_is_stopped(self):
        self.assertEqual(self.slow_agv(3660, 0), "FAILED")
        self.assertEqual((self.actions[-1], self.m.control), ("STOP", "HOLD"))

    def test_window_that_stays_dirty_is_never_completed(self):
        self.assertEqual(self.slow_agv(30, 600, clean=False), "DISPATCHED")  # Still open, not counted as done.
        self.m.stop()
        self.assertEqual(self.states()[0][1], "ABORTED")

    def real_agv(self):
        """Reports of a real AGV: every message also reaches the peer, as over the broker."""
        self.peer.use_robot(False)
        self.count = 0

        def report(suffix, **fields):
            topic = "repair/agv/AGV-01/" + suffix
            payload = json.dumps(dict(agv_id="AGV-01", execution_mode="SIMULATION",
                                      timestamp=stamp(self.peer.utc()), **fields)).encode()
            self.m.receive(topic, payload)
            if suffix == "result":
                self.peer.observe(topic, payload)

        def go(state, count=1, **more):
            for _ in range(count):
                self.clock.advance(1.2)
                task = None if state == "IDLE" else self.m.active["task_id"]
                self.peer.step()  # May already end the task.
                self.count += 1
                report("status", boot_id="agv-1", sequence=self.count, mode="AUTO", state=state, task_id=task,
                       current_area="HOME", **more)
                self.m.tick()

        def accept():
            go("DISPATCHED", ack=dict(task_id=self.m.active["task_id"], accepted=True, reason=None))

        def success():
            job = self.m.active
            report("result", task_id=job["task_id"], equipment_id=job["equipment_id"], error_code=job["error_code"],
                   result="SUCCESS", message="done")
        self.clock.advance(1)
        report("availability", boot_id="agv-1", status="online")
        go("IDLE")
        return go, accept, success

    def test_automatic_dispatch_waits_for_the_first_job(self):
        go, accept, success = self.real_agv()
        self.peer.camera = "FAULT"
        go("IDLE", 5)
        self.assertEqual(self.states(), [])  # Off by default.
        self.peer.camera = "NORMAL"
        self.peer.auto = True
        self.peer.fault("EQ-01")
        go("IDLE")
        self.assertEqual(self.m.active["equipment_id"], "EQ-01")
        accept()
        go("REPAIRING", 3)
        self.peer.camera = "FAULT"
        go("REPAIRING", 10)
        self.assertEqual((self.m.active["equipment_id"], [t["equipment_id"] for t in self.m.queue]), ("EQ-01", ["EQ-02"]))
        self.assertEqual(self.actions, ["RESET"])  # Nothing is sent during the first job.
        success()
        self.peer.faults.discard("EQ-01")  # The button was pressed.
        go("VERIFYING")
        self.assertEqual(self.actions, ["RESET", "VERIFY"])
        go("IDLE", 2)
        self.assertEqual((self.actions[-1], self.m.active["equipment_id"]), ("CLEAN", "EQ-02"))

    def test_clean_look_halfway_does_not_complete(self):
        go, accept, success = self.real_agv()
        self.peer.auto = True
        self.peer.camera = "FAULT"
        go("IDLE", 2)
        accept()
        self.peer.camera = "NORMAL"
        go("REPAIRING", 3)
        self.peer.camera = "FAULT"  # Some dirt is left.
        go("REPAIRING", 3)
        success()
        go("VERIFYING", 10)
        self.assertEqual(self.m.stage, "VERIFYING")
        self.peer.camera = "NORMAL"
        go("VERIFYING")
        self.assertEqual(self.states(), [("EQ-02", "COMPLETED")])
        go("IDLE", 5)
        self.assertEqual(self.actions, ["CLEAN", "VERIFY"])

    def test_real_agv_comes_back_after_the_mock_one(self):
        """12-24: real -> mock -> real while the AGV kept running. Central ignored it from then on."""
        go, accept, success = self.real_agv()
        self.assertEqual(self.m.boot, "agv-1")
        online = lambda: self.m.receive("repair/agv/AGV-01/availability", json.dumps(dict(
            agv_id="AGV-01", execution_mode="SIMULATION", timestamp=stamp(self.peer.utc()), boot_id="agv-1",
            status="online")).encode())
        self.peer.use_robot(True)
        self.step(2)
        online()  # Repeated every few seconds. It must not push the mock one out.
        self.assertTrue(self.m.boot.startswith("mock-"))
        self.peer.use_robot(False)
        self.peer.fault("EQ-01")
        self.assertIsNone(self.m.boot)
        self.clock.advance(1)
        online()
        go("IDLE", 2)
        self.assertEqual((self.m.boot, self.actions), ("agv-1", ["RESET"]))

    def test_agv_clock_a_little_ahead(self):
        frame = lambda ahead, **more: dict(timestamp=stamp(self.peer.utc()+ahead), **more)
        self.assertTrue(self.m.fresh(frame(2, agv_id="AGV-01")))
        self.assertFalse(self.m.fresh(frame(4, agv_id="AGV-01")))
        self.assertFalse(self.m.fresh(frame(2)))  # Equipment decides the recovery, so its rule stays.

    def test_no_new_dispatch_after_stop(self):
        go, accept, success = self.real_agv()
        self.peer.auto = True
        self.peer.camera = "FAULT"
        go("IDLE", 2)
        accept()
        self.m.stop()
        go("IDLE", 5)
        self.assertTrue(self.m.select("AUTO"))
        go("IDLE", 5)
        self.assertEqual(self.actions, ["CLEAN", "STOP"])  # The same dirt is not sent again by itself.
        self.peer.use_robot(True)
        self.assertFalse(self.peer.auto)

    def test_real_agv_takes_over_during_return(self):
        self.peer.scenario("clean")
        self.until(lambda: homing(self.m))
        self.peer.use_robot(False)
        self.step(4)
        self.assertFalse(homing(self.m) or self.m.ready())
        self.peer.use_robot(True)
        self.step(3)
        self.assertEqual((self.m.agv["state"], self.m.agv["current_area"]), ("IDLE", "HOME"))

    def test_no_return_after_failure(self):
        for name in ("failed", "unresolved", "noack"):
            with self.subTest(name):
                self.setUp()
                self.peer.scenario(name)
                self.until(lambda: self.m.control == "HOLD")
                for _ in range(8):
                    self.step()
                    self.assertFalse(homing(self.m))

    def test_stop_and_central_restart(self):
        self.peer.scenario("clean")
        self.step(3)
        self.m.stop()
        self.assertEqual(self.states(), [("EQ-02", "ABORTED")])
        self.m.link(False)
        self.m.link(True)
        self.assertFalse(self.m.ready())
        self.step(2)
        self.assertTrue(self.m.ready())
        self.assertEqual(self.m.control, "HOLD")

    def test_wire_rejects_other_modes(self):
        with self.assertRaises(ValueError):
            self.peer.receive(json.dumps(dict(cmd_string="STOP", execution_mode="REAL")))


if __name__ == "__main__":
    unittest.main()
