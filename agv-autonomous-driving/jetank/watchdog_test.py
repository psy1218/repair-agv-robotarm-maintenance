import json
import time
from control.motor_controller import MotorController


def main():
    cfg = json.load(open("configs/control.json"))
    assert cfg["track_m"] and cfg["left_command_per_mps"], "control.json is not filled"
    print("start motor worker...")
    mc = MotorController(cfg)
    try:
        print("1) one short command (v=0.06 m/s), then NO more commands -> robot must stop by itself within ~0.2 s")
        mc.move(time.monotonic(), 0.06, 0.0)
        t0 = time.monotonic()
        time.sleep(1.5)
        print("   waited %.1f s. Did the robot stop by itself? (it should have moved only ~1 cm)" % (time.monotonic() - t0))
        print("2) expired frame must be refused")
        try:
            mc.move(time.monotonic() - 1.0, 0.06, 0.0)
            print("   FAIL: expired frame was accepted")
        except RuntimeError as e:
            print("   OK refused:", e)
    finally:
        try:
            mc.close()
        except Exception as e:
            print("close:", e)
    print("done")


if __name__ == "__main__":
    main()
