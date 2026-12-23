"""컨베이어 끝단 D435i: 약 유무(깊이) + 종류(HSV 색).

판정 (ROI 안에서만):
  1) 물체 픽셀: 빈 벨트 기준 깊이보다 min_height_m ~ max_height_m 만큼 카메라에 가까운 픽셀
     (빈 벨트 기준 깊이는 tools/test_camera.py에서 'b'로 저장한 ROI 깊이 지도. 카메라가 비스듬해도 됨)
     → max_height_m보다 높은 것(Dobot 흡착 헤드, 손)은 약으로 보지 않음
     use_depth: false 이거나 빈 벨트 기준이 없으면: 등록한 약 색 중 하나인 픽셀을 물체로 봄
  2) present = 물체 픽셀 수 ≥ min_object_px
  3) 종류: 물체 픽셀 중 각 약 HSV 범위에 드는 비율이 가장 큰 약. min_color_ratio 미만이면 None(모름)
check_end()는 frames 장 연속 같은 결과여야 그 결과를 낸다 (조명 흔들림 대비).
is_present()는 1장으로 빠르게 (컨베이어 정지용).
"""
from __future__ import annotations

import logging
import threading
import time
import warnings

import cv2
import numpy as np

from adapters.base import VisionAdapter, fail, guarded, ok
from config import load_yaml, path

log = logging.getLogger(__name__)


def parse_ranges(spec):
    """[[h,s,v],[h,s,v]] 또는 [[lo],[hi],[lo],[hi],...] → [(lo, hi), ...]"""
    flat = list(spec)
    if len(flat) % 2:
        raise ValueError(f"HSV 범위는 [하한, 상한] 쌍이어야 함: {spec}")
    return [(np.array(flat[k], np.uint8), np.array(flat[k + 1], np.uint8)) for k in range(0, len(flat), 2)]


class Analyzer:
    def __init__(self, cfg):
        self.roi = list(cfg.get("roi", [0, 0, 640, 480]))
        self.use_depth = bool(cfg.get("use_depth", True))
        self.min_h = float(cfg.get("min_height_m", 0.008))
        self.max_h = float(cfg.get("max_height_m", 0.045))
        self.min_px = int(cfg.get("min_object_px", 250))
        self.min_ratio = float(cfg.get("min_color_ratio", 0.35))
        self.meds = {k: parse_ranges(v) for k, v in (cfg.get("hsv") or {}).items()}
        self.belt_ref = None          # ROI 크기의 빈 벨트 깊이(m), 0 = 모름

    def crop(self, img):
        x1, y1, x2, y2 = self.roi
        return img[y1:y2, x1:x2]

    def color_masks(self, bgr_roi):
        hsv = cv2.cvtColor(bgr_roi, cv2.COLOR_BGR2HSV)
        out = {}
        for med, ranges in self.meds.items():
            m = np.zeros(hsv.shape[:2], np.uint8)
            for lo, hi in ranges:
                m |= cv2.inRange(hsv, lo, hi)
            out[med] = m > 0
        return out

    def object_mask(self, depth_roi, color_masks):
        if self.use_depth and depth_roi is not None and self.belt_ref is not None \
                and self.belt_ref.shape == depth_roi.shape:
            valid = (depth_roi > 0) & (self.belt_ref > 0)
            h = self.belt_ref - depth_roi
            return valid & (h >= self.min_h) & (h <= self.max_h), "depth"
        if not color_masks:
            return np.zeros(depth_roi.shape if depth_roi is not None else (1, 1), bool), "none"
        any_color = np.zeros(next(iter(color_masks.values())).shape, bool)
        for m in color_masks.values():
            any_color |= m
        return any_color, "color"

    def analyze(self, bgr, depth_m=None):
        c = self.crop(bgr)
        d = self.crop(depth_m) if depth_m is not None else None
        cm = self.color_masks(c)
        obj, how = self.object_mask(d, cm)
        n = int(obj.sum())
        present = n >= self.min_px
        med, best = None, 0.0
        if present:
            for k, m in cm.items():
                r = float((m & obj).sum()) / max(1, n)
                if r > best:
                    med, best = k, r
            if best < self.min_ratio:
                med = None
        return {"present": present, "medication_id": med, "confidence": round(best, 3),
                "object_px": n, "by": how}


class D435iVision(VisionAdapter):
    def __init__(self, cfg):
        self.cfg = dict(cfg)
        calib = load_yaml(cfg.get("calib_file", "config/camera_calib.yaml"), default={})
        if calib.get("roi"):
            self.cfg["roi"] = calib["roi"]
        self.an = Analyzer(self.cfg)
        ref = calib.get("belt_ref_file")
        if ref and path(ref).is_file():
            self.an.belt_ref = np.load(path(ref))
        self.frames_needed = int(self.cfg.get("frames", 3))
        self.pipe = None
        self.align = None
        self.depth_scale = 0.001
        self.lock = threading.Lock()
        self.last = None             # (bgr, depth_m) 마지막 프레임 (도구용)
        self._state = "unknown"

    # ------------------------------------------------------------------ 연결
    @guarded("camera_error")
    def connect(self):
        if self.pipe is not None:
            self._grab()
            self._state = "ok"
            return ok("이미 연결됨")
        import pyrealsense2 as rs
        result = {}

        def start():
            try:
                pipe = rs.pipeline()
                c = rs.config()
                if self.cfg.get("serial"):
                    c.enable_device(str(self.cfg["serial"]))
                w, h, fps = int(self.cfg.get("width", 640)), int(self.cfg.get("height", 480)), int(self.cfg.get("fps", 30))
                c.enable_stream(rs.stream.color, w, h, rs.format.bgr8, fps)
                c.enable_stream(rs.stream.depth, w, h, rs.format.z16, fps)
                prof = pipe.start(c)
                result["pipe"] = pipe
                result["scale"] = prof.get_device().first_depth_sensor().get_depth_scale()
            except Exception as e:  # noqa: BLE001
                result["err"] = e

        t = threading.Thread(target=start, daemon=True)
        t.start()
        t.join(10)
        if t.is_alive():
            return fail("camera_error", "D435i 시작이 10초 안에 끝나지 않음 (USB 3 포트·케이블 확인)")
        if "err" in result:
            return fail("camera_error", f"D435i 시작 실패: {result['err']}")
        self.pipe, self.depth_scale = result["pipe"], result["scale"]
        self.align = rs.align(rs.stream.color)
        for _ in range(15):              # 자동 노출 안정화
            self._grab()
        self._state = "ok"
        how = "깊이" if (self.an.use_depth and self.an.belt_ref is not None) else "색만 (빈 벨트 기준 없음)"
        return ok(f"D435i 연결, ROI {self.an.roi}, 유무 판정: {how}")

    def _grab(self):
        with self.lock:
            frames = self.pipe.wait_for_frames(2000)
            frames = self.align.process(frames)
            color, depth = frames.get_color_frame(), frames.get_depth_frame()
            if not color or not depth:
                raise RuntimeError("D435i 프레임 없음")
            bgr = np.asanyarray(color.get_data()).copy()
            dm = np.asanyarray(depth.get_data()).astype(np.float32) * self.depth_scale
            self.last = (bgr, dm)
            return bgr, dm

    # ------------------------------------------------------------------ 판정
    def analyze_frame(self):
        bgr, dm = self._grab()
        return self.an.analyze(bgr, dm)

    def check_end(self):
        try:
            results = []
            for _ in range(self.frames_needed * 3):        # 최대 frames*3 장 안에 연속 frames 장 일치
                r = self.analyze_frame()
                results.append(r)
                tail = results[-self.frames_needed:]
                if len(tail) == self.frames_needed and \
                        len({(x["present"], x["medication_id"]) for x in tail}) == 1:
                    out = dict(tail[-1])
                    out["confidence"] = round(sum(x["confidence"] for x in tail) / len(tail), 3)
                    self._state = "ok"
                    return out
                time.sleep(0.03)
            last = results[-1]
            log.warning("판정이 흔들림: %s", [(x["present"], x["medication_id"]) for x in results])
            return {"present": last["present"], "medication_id": None, "confidence": 0.0, "unstable": True}
        except Exception as e:  # noqa: BLE001
            self._state = "error"
            log.error("check_end 실패: %s", e)
            return {"present": False, "medication_id": None, "confidence": 0.0, "error": str(e)}

    def is_present(self):
        try:
            return self.analyze_frame()["present"]
        except Exception as e:  # noqa: BLE001
            log.error("is_present 실패: %s", e)
            self._state = "error"
            return None

    def capture_belt_reference(self, n=20):
        """빈 벨트 상태에서 ROI 깊이 지도(중앙값) — 0(측정 안 됨)은 제외."""
        stack = []
        for _ in range(n):
            _, dm = self._grab()
            stack.append(self.an.crop(dm))
        s = np.stack(stack).astype(np.float32)
        s[s <= 0] = np.nan
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)     # 한 번도 측정 안 된 픽셀 → 0으로
            ref = np.nanmedian(s, axis=0)
        ref = np.nan_to_num(ref, nan=0.0).astype(np.float32)
        self.an.belt_ref = ref
        return ref

    def stop(self):
        pass

    def close(self):
        if self.pipe is not None:
            try:
                self.pipe.stop()
            except Exception:  # noqa: BLE001
                pass
            self.pipe = None
