"""Working Area 인식 (HSV). Python 3.6 / OpenCV 4.1 호환. 모터·카메라에 의존하지 않는다.

사용:
    cfg = load_config("hsv_config.json")
    result = detect(frame_bgr, cfg)          # {"HOME": {...}, "EQ-01": {...}, ...}
    f = ConfirmFilter(["HOME", "EQ-01", "EQ-02"], need_frames=5)
    area = f.update(result)                  # 연속 프레임 확인을 통과한 구역 ID 또는 None

설정 파일 형식(hsv_config.json):
{
  "min_area_px": 400,
  "roi": [0.4, 1.0],                  # 화면 세로 비율 (위쪽, 아래쪽). 아래쪽 = 가까운 바닥
  "areas": {
    "HOME":  {"ranges": [[[40,80,60],[80,255,255]]]},
    "EQ-01": {"ranges": [[[0,100,60],[10,255,255]], [[170,100,60],[180,255,255]]]},
    "EQ-02": {"ranges": [[[100,100,60],[130,255,255]]]}
  }
}
빨강은 Hue가 0과 180 양끝에 걸치므로 범위 2개로 적는다. 아래 값은 예시이며 실제 조명에서 측정해야 한다.
"""
import json
import os

import cv2
import numpy as np

DEFAULT_CONFIG = {
    "min_area_px": 400,
    "roi": [0.4, 1.0],
    "areas": {},
}


def load_config(path):
    """JSON 설정을 읽는다. 파일이 없으면 빈 구역 설정을 돌려준다."""
    cfg = dict(DEFAULT_CONFIG)
    cfg["areas"] = {}
    if os.path.exists(path):
        with open(path, "r") as f:
            loaded = json.load(f)
        cfg.update(loaded)
    validate_config(cfg)
    return cfg


def save_config(cfg, path):
    validate_config(cfg)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2, sort_keys=True)
    os.replace(tmp, path)  # 저장 도중 끊겨도 기존 파일이 깨지지 않게 한다


def validate_config(cfg):
    roi = cfg["roi"]
    if not (0.0 <= roi[0] < roi[1] <= 1.0):
        raise ValueError("roi must satisfy 0 <= top < bottom <= 1")
    if cfg["min_area_px"] <= 0:
        raise ValueError("min_area_px must be positive")
    for area_id, area in cfg["areas"].items():
        if not area.get("ranges"):
            raise ValueError("area %s has no ranges" % area_id)
        for lo, hi in area["ranges"]:
            if len(lo) != 3 or len(hi) != 3:
                raise ValueError("range of %s must have 3 values" % area_id)
            if not (0 <= lo[0] <= hi[0] <= 180):
                raise ValueError("H range of %s must be within 0..180 and lo<=hi" % area_id)
            for i in (1, 2):
                if not (0 <= lo[i] <= hi[i] <= 255):
                    raise ValueError("S/V range of %s must be within 0..255 and lo<=hi" % area_id)


def make_mask(hsv, ranges):
    """여러 범위의 합집합 마스크."""
    mask = np.zeros(hsv.shape[:2], dtype=np.uint8)
    for lo, hi in ranges:
        mask |= cv2.inRange(hsv, np.array(lo, dtype=np.uint8), np.array(hi, dtype=np.uint8))
    return mask


def clean_mask(mask):
    """작은 잡음 제거 후 작은 구멍 메우기."""
    kernel = np.ones((3, 3), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    return mask


def largest_contour(mask):
    contours = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = contours[0] if len(contours) == 2 else contours[1]  # OpenCV 3/4 호환
    if not contours:
        return None, 0.0
    best = max(contours, key=cv2.contourArea)
    return best, float(cv2.contourArea(best))


def detect(frame_bgr, cfg):
    """한 프레임에서 구역별 검출 결과를 돌려준다.

    각 구역: {"found": bool, "area_px": float, "bbox": (x, y, w, h) 또는 None,
              "center": (cx, cy) 또는 None}   좌표는 원본 프레임 기준.
    found는 한 프레임의 검출일 뿐이다. 도착 판정은 ConfirmFilter를 거쳐야 한다.
    """
    h, w = frame_bgr.shape[:2]
    top = int(h * cfg["roi"][0])
    bottom = int(h * cfg["roi"][1])
    roi = frame_bgr[top:bottom, :]
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    out = {}
    for area_id, area in cfg["areas"].items():
        mask = clean_mask(make_mask(hsv, area["ranges"]))
        contour, size = largest_contour(mask)
        if contour is None or size < cfg["min_area_px"]:
            out[area_id] = {"found": False, "area_px": size, "bbox": None, "center": None}
            continue
        x, y, bw, bh = cv2.boundingRect(contour)
        out[area_id] = {
            "found": True,
            "area_px": size,
            "bbox": (x, y + top, bw, bh),
            "center": (x + bw // 2, y + top + bh // 2),
        }
    return out


def best_area(result):
    """검출된 구역 중 가장 큰 것의 ID. 없으면 None."""
    found = [(v["area_px"], k) for k, v in result.items() if v["found"]]
    return max(found)[1] if found else None


class ConfirmFilter(object):
    """같은 구역이 need_frames 프레임 연속으로 가장 크게 검출될 때만 그 ID를 돌려준다.

    색 한 번 검출로 도착을 판단하지 않기 위한 장치. 한 프레임이라도 끊기면 처음부터 센다.
    """

    def __init__(self, area_ids, need_frames=5):
        if need_frames < 1:
            raise ValueError("need_frames must be >= 1")
        self.area_ids = list(area_ids)
        self.need_frames = need_frames
        self._candidate = None
        self._count = 0

    def reset(self):
        self._candidate = None
        self._count = 0

    def update(self, result):
        area = best_area(result)
        if area is None or area not in self.area_ids:
            self.reset()
            return None
        if area == self._candidate:
            self._count += 1
        else:
            self._candidate = area
            self._count = 1
        return area if self._count >= self.need_frames else None


def suggest_range(frame_bgr, rect, low_pct=2, high_pct=98, margin=(5, 30, 30)):
    """프레임의 사각형(x, y, w, h) 안 픽셀로 HSV min/max를 제안한다.

    Hue는 원형이라 빨강처럼 0과 180에 걸치면 범위 2개를 돌려준다.
    반환: [[lo, hi], ...]  (설정 파일의 ranges에 그대로 넣는다)
    측정값은 이 한 장의 조명에서만 맞다. 위치·각도를 바꿔 여러 번 수집해 합쳐야 한다.
    """
    x, y, w, h = rect
    patch = frame_bgr[y:y + h, x:x + w]
    if patch.size == 0:
        raise ValueError("empty sample rectangle")
    hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(np.int32)
    s_lo, s_hi = np.percentile(hsv[:, 1], [low_pct, high_pct])
    v_lo, v_hi = np.percentile(hsv[:, 2], [low_pct, high_pct])
    s_lo, s_hi = max(0, int(s_lo) - margin[1]), min(255, int(s_hi) + margin[1])
    v_lo, v_hi = max(0, int(v_lo) - margin[2]), min(255, int(v_hi) + margin[2])

    hue = hsv[:, 0]
    # 빨강 판정: Hue가 양끝(<=15 와 >=165)에 모두 상당수 있으면 둘로 나눈다
    low_end = np.mean(hue <= 15)
    high_end = np.mean(hue >= 165)
    if low_end > 0.1 and high_end > 0.1:
        a = hue[hue <= 90]
        b = hue[hue > 90]
        r1 = [[0, s_lo, v_lo], [min(180, int(np.percentile(a, high_pct)) + margin[0]), s_hi, v_hi]]
        r2 = [[max(0, int(np.percentile(b, low_pct)) - margin[0]), s_lo, v_lo], [180, s_hi, v_hi]]
        return [r1, r2]
    h_lo, h_hi = np.percentile(hue, [low_pct, high_pct])
    h_lo, h_hi = max(0, int(h_lo) - margin[0]), min(180, int(h_hi) + margin[0])
    return [[[h_lo, s_lo, v_lo], [h_hi, s_hi, v_hi]]]


def merge_ranges(existing, new):
    """여러 번 수집한 범위를 합친다. 구간 목록을 이어 붙인다(겹침은 그대로 둔다: 합집합 마스크라 문제없음)."""
    return list(existing) + list(new)


def draw_overlay(frame_bgr, result):
    """검출된 구역의 박스와 ID, 면적을 그린 복사본."""
    img = frame_bgr.copy()
    for area_id, v in result.items():
        if v["found"]:
            x, y, w, h = v["bbox"]
            cv2.rectangle(img, (x, y), (x + w, y + h), (0, 255, 0), 2)
            cv2.putText(img, "%s %d" % (area_id, int(v["area_px"])), (x, max(12, y - 4)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 0), 1)
    return img
