import json
from pathlib import Path
import unittest

from central.mock_peer import COMMAND, Peer
from central.scheduler import Central
from simulator.agv_simulator import Clock


class MockPeerTest(unittest.TestCase):
    """The peer and the controller exchange real wire payloads, without a broker."""

    def setUp(self):
        self.clock = Clock()
        utc = lambda: 1_800_000_000 + self.clock()
        cfg = json.loads(Path("central/config.example.json").read_text(encoding="utf8"))
        self.actions = []
        self.m = Central(cfg, self.command, ":memory:", utc, self.clock)
        self.addCleanup(self.m.db.close)
        self.peer = Peer(lambda topic, data, qos, retain: self.m.receive(topic, data.encode()), utc)
        self.m.link(True)
        self.step()

    def command(self, topic, payload, qos, retain):
        self.assertEqual(topic, COMMAND)
        data = json.loads(payload)
        self.actions.append(data["cmd_string"])
        if data["cmd_string"] in ("RESET", "CLEAN"):
            self.peer.command, self.peer.index = data, 0
            self.peer.done.add(data["task_id"])
        else:
            self.peer.command = None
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
