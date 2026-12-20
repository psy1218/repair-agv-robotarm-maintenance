"""Mapping at the existing MQTT v1 boundary. No broker or hardware imports."""
from common.constants import WORK


def central_state(internal):
    if internal == "ACCEPTED":
        return "DISPATCHED"
    if internal in ("ARRIVED", "DOCKED", "SETTLING"):
        return "DOCKING"
    if internal in WORK:
        return "REPAIRING"
    return "FAILED" if internal == "UNRESOLVED" else internal


def agv_status(executor):
    with executor.lock:
        return dict(agv_id="AGV-01", task_id=(executor.task or {}).get("task_id"),
                    mode="MANUAL" if executor.manual else "AUTO",
                    state=central_state(executor.state), current_area=executor.area)


def on_disconnect(executor):
    executor.set_connected(False)


def status_frame(executor, boot_id, sequence, timestamp, ack=None):
    frame = agv_status(executor)
    frame.update(boot_id=boot_id, sequence=sequence, timestamp=timestamp,
                 execution_mode=executor.mode)
    if ack is not None:
        frame["ack"] = ack
    return frame
