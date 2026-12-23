"""HW 없이 전체 흐름을 돌리는 Mock 어댑터.

장비 4개가 가상의 '작업대'(MockWorld)를 공유한다:
  SO-ARM이 슬롯에서 집으면 손에, 컨베이어에 놓으면 시작점에, 컨베이어가 돌면 끝단에,
  Dobot이 집으면 Dobot 손에 약이 있다. 그래서 카메라 Mock이 실제처럼 '있음/없음/종류'를 돌려준다.

devices.yaml의 mock:
  delay_s: 1.0                      # 동작마다 기다리는 시간
  slots: {A1: MED_A, A2: MED_B}     # 슬롯에 들어 있는 약 (wrong_medication 시험용으로 바꿔 볼 수 있음)
  fail: {soarm.pick_from_slot: soarm_grasp_failed}   # 실패 주입 (메서드: error_code)
"""
from __future__ import annotations

import threading
import time

from .base import ConveyorAdapter, DobotAdapter, SoArmAdapter, VisionAdapter, fail, ok


class MockWorld:
    def __init__(self, cfg):
        self.cfg = cfg or {}
        self.delay = float(self.cfg.get("delay_s", 1.0))
        self.slots = dict(self.cfg.get("slots", {"A1": "MED_A", "A2": "MED_B"}))
        self.fails = dict(self.cfg.get("fail", {}) or {})
        self.soarm_hand = None
        self.conv_start = None
        self.conv_end = None
        self.dobot_hand = None
        self.basket = []
        self.stop_event = threading.Event()

    def wait(self, scale=1.0):
        end = time.monotonic() + self.delay * scale
        while time.monotonic() < end:
            if self.stop_event.is_set():
                raise RuntimeError("stop() 요청")
            time.sleep(0.05)

    def injected(self, key):
        return self.fails.get(key)


class _MockBase:
    name = ""

    def __init__(self, world):
        self.w = world
        self._state = "unknown"

    def connect(self):
        self.w.stop_event.clear()
        self._state = "ok"
        return ok("mock 연결")

    def stop(self):
        self.w.stop_event.set()

    def _try(self, method, fn, code):
        inj = self.w.injected(f"{self.name}.{method}")
        try:
            self.w.wait()
        except RuntimeError as e:
            return fail(code, str(e))
        if inj:
            return fail(inj, f"mock 실패 주입: {self.name}.{method}")
        return fn()


class MockSoArm(_MockBase, SoArmAdapter):
    name = "soarm"

    def home(self):
        return self._try("home", lambda: ok("홈"), "soarm_error")

    def slots(self):
        return list(self.w.slots)

    def pick_from_slot(self, slot, medication_id=None):
        def do():
            med = self.w.slots.get(slot)
            if med is None:
                return fail("soarm_grasp_failed", f"슬롯 {slot}에 약 없음 (mock)")
            self.w.soarm_hand = med
            return ok(f"{slot}에서 집음", slot=slot)
        return self._try("pick_from_slot", do, "soarm_error")

    def place_on_conveyor(self):
        def do():
            if self.w.soarm_hand is None:
                return fail("soarm_error", "손에 약 없음 (mock)")
            self.w.conv_start, self.w.soarm_hand = self.w.soarm_hand, None
            return ok("컨베이어 시작점에 놓고 홈")
        return self._try("place_on_conveyor", do, "soarm_error")


class MockConveyor(_MockBase, ConveyorAdapter):
    name = "conveyor"

    def run_to_end(self, timeout_s):
        def do():
            if self.w.conv_start is None:
                return fail("conveyor_timeout", "시작점에 약 없음 → 끝단 도착 없음 (mock)")
            self.w.conv_end, self.w.conv_start = self.w.conv_start, None
            return ok("끝단 도착")
        return self._try("run_to_end", do, "conveyor_error")


class MockVision(_MockBase, VisionAdapter):
    name = "camera"

    def check_end(self):
        self.w.wait(0.3)
        med = self.w.conv_end
        return {"present": med is not None, "medication_id": med, "confidence": 0.95 if med else 0.0}

    def is_present(self):
        return self.w.conv_end is not None


class MockDobot(_MockBase, DobotAdapter):
    name = "dobot"

    def home(self):
        return self._try("home", lambda: ok("홈"), "dobot_error")

    def pick_from_conveyor_end(self, offset_mm=(0.0, 0.0)):
        def do():
            if self.w.conv_end is None:
                return fail("dobot_grasp_failed", "끝단에 약 없음 (mock)")
            self.w.dobot_hand, self.w.conv_end = self.w.conv_end, None
            return ok("끝단에서 집음")
        return self._try("pick_from_conveyor_end", do, "dobot_error")

    def place_into_robot_basket(self):
        def do():
            if self.w.dobot_hand is None:
                return fail("dobot_error", "손에 약 없음 (mock)")
            self.w.basket.append(self.w.dobot_hand)
            self.w.dobot_hand = None
            return ok("바구니에 놓고 홈", basket=list(self.w.basket))
        return self._try("place_into_robot_basket", do, "dobot_error")
