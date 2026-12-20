"""NavigationService 골격 (Python 3.6 호환, 하드웨어 직접 의존 없음).

지시서 22~23장의 인터페이스:
    initialize(), navigate_to(equipment_id), stop(), get_current_area(),
    is_stopped(), is_docked(), get_status(), abort()

모터·카메라·주행 방식은 밖에서 주입한다(그래서 PC에서 가짜 객체로 시험할 수 있다):
    motors       : set_motors(left, right), stop()          (jetbot.Robot 과 같은 모양)
    frame_source : 인자 없는 함수. 최신 BGR 프레임 1장을 돌려준다
    follower     : 함수(frame) -> (left, right)  (Road Following 추론 결과를 모터 값으로)
    area_cfg     : working_area.load_config() 결과

내부 상태: IDLE, NAVIGATING, ARRIVED, DOCKING, DOCKED, STOPPED, FAILED, ABORTED
AGV 전체 상태와 WORK_READY 는 Agent 04 가 정한다. 여기서는 판단하지 않는다.

한계(중요):
- is_stopped() 는 "정지 명령을 낸 뒤 settle_s 초가 지났다"는 뜻이다. 속도 센서가 없어 실제 정지를 측정하지 않는다.
- 도킹은 1단계(고정 위치 + 물리 가이드)의 자리표시다. 도착 확인 후 저속 접근 없이 정지만 한다.
  접근 거리·허용 오차는 소윤 님의 로봇팔 조건을 받아 정한다.
"""
import threading
import time

import working_area as wa

SUPPORTED = ("HOME", "EQ-01", "EQ-02")
IGNORE_PREFIX = "_"

IDLE = "IDLE"
NAVIGATING = "NAVIGATING"
ARRIVED = "ARRIVED"
DOCKING = "DOCKING"
DOCKED = "DOCKED"
STOPPED = "STOPPED"
FAILED = "FAILED"
ABORTED = "ABORTED"

DEFAULTS = {
    "period_s": 0.05,        # 제어 루프 주기
    "confirm_frames": 5,     # 같은 구역이 연속 몇 프레임 보여야 확정하는지
    "timeout_s": 60.0,       # 이 시간 안에 못 도착하면 FAILED
    "settle_s": 1.0,         # 정지 명령 후 정지로 간주하기까지의 시간(제안값, 소윤 님과 합의 필요)
    "max_output": 0.4,       # 모터 값 절댓값 상한
}


class NavigationService(object):
    def __init__(self, motors, frame_source, follower, area_cfg, config=None):
        self._motors = motors
        self._frame_source = frame_source
        self._follower = follower
        self._area_cfg = area_cfg
        self._cfg = dict(DEFAULTS)
        if config:
            self._cfg.update(config)
        self._lock = threading.Lock()
        self._thread = None
        self._cancel = threading.Event()
        self._state = IDLE
        self._target = None
        self._current_area = None
        self._error = None
        self._stop_time = None      # 마지막으로 정지 명령을 낸 시각
        self._confirm = None
        self._initialized = False

    # ---- 공개 인터페이스 -------------------------------------------------
    def initialize(self):
        """설정 검증 후 모터를 정지 상태로 만든다."""
        # 이름이 "_"로 시작하는 구역은 "무시용"(목적지 아님). 검출은 하되 도착으로 치지 않는다.
        unknown = [a for a in self._area_cfg["areas"]
                   if a not in SUPPORTED and not a.startswith(IGNORE_PREFIX)]
        if unknown:
            raise ValueError("unsupported area ids in config: %s" % unknown)
        missing = [a for a in SUPPORTED if a not in self._area_cfg["areas"]]
        if missing:
            raise ValueError("areas not calibrated: %s" % missing)
        self._safe_stop()
        self._confirm = wa.ConfirmFilter(SUPPORTED, self._cfg["confirm_frames"])
        self._initialized = True
        self._set(IDLE, error=None)

    def navigate_to(self, equipment_id):
        """비동기. 시작하면 곧바로 돌아오고, 진행은 get_status()로 확인한다.
        시작할 수 없으면 False 를 돌려준다(상태·원인은 get_status()의 error)."""
        with self._lock:
            if not self._initialized:
                self._error = "not initialized"
                return False
            if equipment_id not in SUPPORTED:
                self._error = "unsupported destination: %r" % (equipment_id,)
                return False
            if self._state in (NAVIGATING, DOCKING):
                self._error = "busy: %s" % self._state
                return False
            self._target = equipment_id
            self._error = None
            self._state = NAVIGATING
            self._cancel.clear()
            self._confirm.reset()
            self._current_area = None
        self._thread = threading.Thread(target=self._run, args=(equipment_id,))
        self._thread.daemon = True
        self._thread.start()
        return True

    def stop(self):
        """즉시 정지하고 STOPPED. 같은 목적지로 다시 navigate_to 할 수 있다."""
        self._cancel.set()
        self._safe_stop()
        self._join()
        with self._lock:
            if self._state in (NAVIGATING, DOCKING, IDLE):
                self._state = STOPPED
        self._safe_stop()

    def abort(self):
        """작업 취소. 정지하고 ABORTED."""
        self._cancel.set()
        self._safe_stop()
        self._join()
        with self._lock:
            if self._state not in (IDLE,):
                self._state = ABORTED
            self._target = None
        self._safe_stop()

    def get_current_area(self):
        with self._lock:
            return self._current_area

    def is_stopped(self):
        """정지 명령 후 settle_s 가 지났으면 True. 실제 속도를 측정한 값이 아니다."""
        with self._lock:
            if self._stop_time is None:
                return False
            return (time.monotonic() - self._stop_time) >= self._cfg["settle_s"]

    def is_docked(self):
        with self._lock:
            return self._state == DOCKED and self._stop_time is not None

    def get_status(self):
        with self._lock:
            return {
                "state": self._state,
                "current_area": self._current_area,
                "target_area": self._target,
                "base_stopped": self._stop_time is not None
                and (time.monotonic() - self._stop_time) >= self._cfg["settle_s"],
                "docking_confirmed": self._state == DOCKED,
                "error": self._error,
            }

    # ---- 내부 -----------------------------------------------------------
    def _set(self, state, error=None):
        with self._lock:
            self._state = state
            self._error = error

    def _safe_stop(self):
        try:
            self._motors.stop()
        finally:
            with self._lock:
                self._stop_time = time.monotonic()

    def _join(self):
        t = self._thread
        if t is not None and t is not threading.current_thread():
            t.join(timeout=2.0)

    def _clip(self, v):
        m = self._cfg["max_output"]
        return max(-m, min(m, v))

    def _run(self, target):
        deadline = time.monotonic() + self._cfg["timeout_s"]
        try:
            while not self._cancel.is_set():
                if time.monotonic() > deadline:
                    self._safe_stop()
                    self._set(FAILED, "timeout before reaching %s" % target)
                    return
                frame = self._frame_source()
                if frame is None:
                    raise RuntimeError("no camera frame")
                result = wa.detect(frame, self._area_cfg)
                confirmed = self._confirm.update(result)
                if confirmed is not None:
                    with self._lock:
                        self._current_area = confirmed
                    if confirmed == target:
                        break          # 도착
                    # 다른 구역은 지나가는 중이므로 무시하고 계속 간다
                left, right = self._follower(frame)
                with self._lock:
                    self._stop_time = None   # 움직이는 중
                self._motors.set_motors(self._clip(left), self._clip(right))
                time.sleep(self._cfg["period_s"])
            else:
                return  # stop()/abort() 가 상태를 정한다
            # 도착: 정지 -> 도킹(1단계: 정지 후 settle) -> DOCKED
            self._safe_stop()
            self._set(ARRIVED)
            self._set(DOCKING)
            if self._cancel.wait(self._cfg["settle_s"]):
                return
            with self._lock:
                if self._state == DOCKING and not self._cancel.is_set():
                    self._state = DOCKED
        except Exception as exc:  # 어떤 오류든 먼저 정지한다
            try:
                self._safe_stop()
            finally:
                self._set(FAILED, "%s: %s" % (type(exc).__name__, exc))
