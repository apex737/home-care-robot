"""D435i — 컨베이어 끝 지점(ROI)에 모형 약이 도착했는지, 무슨 색인지 판별한다.

색 범위는 so101-mobile-pick/vision/camera.py 와 같게 둔다(같은 3D 프린팅 색).
Real 은 pyrealsense2 + opencv:  pip install pyrealsense2 opencv-python-headless numpy
source 가 숫자면 일반 USB 카메라(OpenCV)로 연다 — D435i 없이 노트북 카메라로 시험할 때.
"""
import time

from . import StepFailed, require

COLOR_RANGES = {   # HSV, OpenCV 범위(H 0~179)
    "red": [((0, 110, 70), (5, 255, 255)), ((175, 110, 70), (179, 255, 255))],
    "yellow": [((16, 80, 70), (34, 255, 255))],
    "green": [((36, 70, 50), (85, 255, 255))],
    "blue": [((90, 80, 60), (125, 255, 255))],
}


def count_colors(bgr, roi=None):
    """ROI 안의 색별 픽셀 수 {"red": 1234, ...}"""
    import cv2
    import numpy as np
    if roi:
        x1, y1, x2, y2 = roi
        bgr = bgr[y1:y2, x1:x2]
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    counts = {}
    for color, ranges in COLOR_RANGES.items():
        mask = np.zeros(hsv.shape[:2], np.uint8)
        for lo, hi in ranges:
            mask |= cv2.inRange(hsv, np.array(lo, np.uint8), np.array(hi, np.uint8))
        counts[color] = int(cv2.countNonZero(mask))
    return counts


def judge(counts, min_pixels):
    """가장 많은 색이 min_pixels 이상이면 그 색, 아니면 None(도착 안 함)"""
    color, n = max(counts.items(), key=lambda kv: kv[1])
    return color if n >= min_pixels else None


class MockCamera:
    name = "mock"

    def __init__(self, cfg, speed=1.0, log=print):
        self.speed = speed
        self.log = log
        self.expect = None   # Station 이 기대 색을 알려 주면 그 색으로 판별한 척

    def health(self):
        return "ok"

    def detect(self):
        self.log("camera", "[mock] 컨베이어 끝 촬영 → 색 판별")
        time.sleep(1.0 / self.speed)
        return {"color": self.expect, "counts": {self.expect: 2000} if self.expect else {}}

    def close(self):
        pass


class RealCamera:
    name = "real"

    def __init__(self, cfg, speed=1.0, log=print):
        self.log = log
        self.roi = require(cfg.get("roi"), "camera.roi")
        self.min_pixels = int(cfg.get("min_pixels", 400))
        self.source = cfg.get("source", "realsense")
        w, h = int(cfg.get("width", 640)), int(cfg.get("height", 480))
        self.pipe = None
        self.cap = None
        if self.source == "realsense":
            import pyrealsense2 as rs
            self.pipe = rs.pipeline()
            c = rs.config()
            c.enable_stream(rs.stream.color, w, h, rs.format.bgr8, 30)
            self.pipe.start(c)
            for _ in range(15):          # 자동 노출 안정화
                self.pipe.wait_for_frames()
        else:
            import cv2
            self.cap = cv2.VideoCapture(int(self.source))
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
        self.status = "ok"
        self.log("camera", f"연결 {self.source} roi={self.roi}")

    def frame(self):
        if self.pipe:
            import numpy as np
            f = self.pipe.wait_for_frames().get_color_frame()
            return np.asanyarray(f.get_data())
        ok, img = self.cap.read()
        if not ok:
            raise RuntimeError("카메라 프레임을 읽지 못함")
        return img

    def health(self):
        # heartbeat 스레드에서 불림 — 판별 중 카메라에 동시에 접근하지 않도록 마지막 상태만 돌려준다
        return self.status

    def detect(self, frames=5):
        """여러 프레임 색별 픽셀 수의 중앙값으로 판별"""
        try:
            samples = [count_colors(self.frame(), self.roi) for _ in range(frames)]
            self.status = "ok"
        except Exception as e:
            self.status = "error"
            raise StepFailed("camera_error") from e
        counts = {c: sorted(s[c] for s in samples)[len(samples) // 2] for c in COLOR_RANGES}
        return {"color": judge(counts, self.min_pixels), "counts": counts}

    def close(self):
        try:
            if self.pipe:
                self.pipe.stop()
            if self.cap:
                self.cap.release()
        except Exception:
            pass


def create(kind, cfg, speed, log):
    return RealCamera(cfg, speed, log) if kind == "real" else MockCamera(cfg, speed, log)
