"""Agent 04 owns authorization. Only its TaskExecutor may call start."""
from copy import deepcopy
from threading import Event, Lock, Thread
from time import monotonic

from common.constants import TASKS
from common.interfaces import ArmController as ArmPort
from common.protocol import positive
from agv.drivers.arm.mock import MockDriver
from agv.pose_manager import CLEAN, RESET, PoseManager


class ArmController(ArmPort):
    def __init__(self, config, driver=None, clock=monotonic):
        self._mode = config["execution_mode"]
        self._clock = clock
        self._ttl = config["status_ttl_sec"]
        self._timeout = config["work_timeout_sec"]
        if not positive(self._ttl) or not positive(self._timeout):
            raise ValueError("finite positive arm timers required")
        self._driver = MockDriver() if driver is None else driver
        self._poses = PoseManager(self._driver)
        self._lock = Lock()
        self._cancel = Event()
        self._worker = None
        self._seen = set()
        self._status = dict(execution_mode=self._mode, updated_at=None,
                            ready=False, busy=False, arm_safe=False,
                            result=None, error=None, task_id=None)

    def initialize(self):
        with self._lock:
            if self._worker or self._cancel.is_set():
                return False
            if self._mode != "SIMULATION" or not isinstance(self._driver, MockDriver):
                self._fail("REAL_DISABLED", "hardware motion unavailable")
                return False
            try:
                position, stopped = self._driver.sample()
                if position != "HOME" or stopped is not True:
                    raise ValueError("unverified initial pose")
            except Exception as exc:
                self._fail("INITIALIZATION", str(exc))
                return False
            self._status.update(ready=True, arm_safe=True, updated_at=self._clock())
            self._worker = Thread(target=self._run, daemon=True)
            self._worker.start()
            return True

    def get_status(self):
        with self._lock:
            snapshot = deepcopy(self._status)
        stamp = snapshot["updated_at"]
        if stamp is None or not 0 <= self._clock() - stamp < self._ttl:
            snapshot.update(ready=False, arm_safe=False)
        return snapshot

    def start(self, task):
        if not isinstance(task, dict):
            return False
        tid, target = task.get("task_id"), task.get("equipment_id")
        cmd = task.get("cmd_string")
        if (not isinstance(tid, str) or not tid.strip()
                or target not in ("EQ-01", "EQ-02")
                or TASKS[target] != (task.get("error_code"), cmd)
                or task.get("arg_string", target) != target
                or task.get("execution_mode") != self._mode):
            return False
        with self._lock:
            s = self._status
            now = self._clock()
            if (not s["ready"] or not s["arm_safe"] or tid in self._seen
                    or not 0 <= now - s["updated_at"] < self._ttl):
                return False
            self._seen.add(tid)
            self._steps = CLEAN if cmd == "CLEAN" else RESET
            self._deadline = now + self._timeout
            s.update(task_id=tid, ready=False, arm_safe=False, busy=True, result=None)
            return True

    def _fail(self, code, message):
        self._status.update(ready=False, busy=False, arm_safe=False, result="FAILED",
                            error=dict(code=code, message=message))
        self._cancel.set()

    def abort(self):
        with self._lock:
            if not self._cancel.is_set():
                self._fail("ABORTED", "stop requested")
        return True

    def close(self):
        self.abort()
        if self._worker:
            self._worker.join(timeout=1)

    def _run(self):
        try:
            while not self._cancel.wait(0.02):
                with self._lock:
                    working = self._status["busy"]
                if working:
                    for pose in self._steps:
                        if not self._move(pose):
                            return
                else:
                    position, stopped = self._driver.sample()
                    with self._lock:
                        if self._cancel.is_set():
                            return
                        if position != "HOME" or stopped is not True:
                            raise ValueError("lost safe pose")
                        self._status.update(updated_at=self._clock())
        except Exception as exc:
            with self._lock:
                if not self._cancel.is_set():
                    self._fail("DRIVER", str(exc))
        finally:
            self._driver.stop()

    def _move(self, pose):
        with self._lock:
            if self._cancel.is_set():
                return False
            if self._clock() >= self._deadline:
                self._fail("TIMEOUT", pose)
                return False
            # Only the in-memory MockDriver enqueue runs under this lock.
            self._poses.move_to_pose(pose)
        while not self._cancel.wait(0.02):
            position, stopped = self._driver.sample()
            with self._lock:
                if self._cancel.is_set():
                    return False
                now = self._clock()
                self._status.update(updated_at=now)
                if now >= self._deadline:
                    self._fail("TIMEOUT", pose)
                    return False
                if position == pose and stopped is True:
                    if pose == "HOME":
                        self._status.update(busy=False, ready=True, arm_safe=True,
                                            result="SUCCESS")
                    return True
        return False
