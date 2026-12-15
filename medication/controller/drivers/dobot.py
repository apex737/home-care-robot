"""Dobot Magician — 보관 슬롯에서 모형 약을 집어 컨베이어 시작점에 놓는다.

Real 은 pydobot(USB 시리얼) 사용:  ~/med-venv/bin/pip install pydobot
좌표는 Dobot 기준 [x, y, z, r] (mm, 도). tools/dobot_teach.py 로 측정해 config.json 에 저장.
"""
import time

from . import StepFailed, require


class MockDobot:
    name = "mock"

    def __init__(self, cfg, speed=1.0, log=print):
        self.speed = speed
        self.log = log

    def health(self):
        return "ok"

    def pick_to_conveyor(self, slot):
        self.log("dobot", f"[mock] 슬롯 {slot} 위로 → 내려가 집기 → 들어 올리기")
        time.sleep(1.5 / self.speed)
        self.log("dobot", "[mock] 컨베이어 시작점 위로 → 내려놓기 → 홈")
        time.sleep(1.0 / self.speed)

    def close(self):
        pass


class MagicianDobot:
    name = "real"

    def __init__(self, cfg, speed=1.0, log=print):
        self.log = log
        self.cfg = cfg
        port = require(cfg.get("port"), "dobot.port")
        self.home = require(cfg.get("home"), "dobot.home")
        self.drop = require(cfg.get("conveyor_drop"), "dobot.conveyor_drop")
        self.slots = cfg.get("slots") or {}
        self.dz = float(cfg.get("approach_dz", 40))
        self.effector = cfg.get("end_effector", "suction")
        try:
            from pydobot import Dobot  # 실물일 때만 필요
        except ImportError as e:
            raise RuntimeError("pydobot 이 없습니다: pip install pydobot") from e
        self.log("dobot", f"연결 중 {port}")
        self.dev = Dobot(port=port, verbose=False)
        self._hold(False)
        self._move(self.home)
        self.status = "ok"
        self.log("dobot", "연결·홈 완료")

    def health(self):
        # heartbeat 스레드에서 불림 — 작업 중 시리얼 포트에 동시에 접근하지 않도록 마지막 상태만 돌려준다
        return self.status

    # ------------------------------------------------------------------
    def _move(self, p, dz=0.0):
        x, y, z, r = p
        self.dev.move_to(x, y, z + dz, r, wait=True)

    def _hold(self, on):
        if self.effector == "gripper":
            self.dev.grip(on)
        else:
            self.dev.suck(on)
        time.sleep(0.4)

    def pick_to_conveyor(self, slot):
        target = self.slots.get(slot)
        if target is None:
            raise StepFailed(f"unknown_slot:{slot}")
        try:
            self.log("dobot", f"슬롯 {slot} {target}")
            self._move(target, self.dz)          # 위에서 접근
            self._move(target)                   # 내려가서
            self._hold(True)                     # 집기(흡착)
            self._move(target, self.dz)          # 들어 올리기
            self.log("dobot", f"컨베이어 시작점 {self.drop}")
            self._move(self.drop, self.dz)
            self._move(self.drop)
            self._hold(False)                    # 놓기
            self._move(self.drop, self.dz)
            self._move(self.home)
        except StepFailed:
            raise
        except Exception as e:
            self.status = "error"
            self.log("dobot", f"오류 {type(e).__name__}: {e}")
            raise StepFailed("dobot_error") from e
        self.status = "ok"

    def close(self):
        try:
            self._hold(False)
            self.dev.close()
        except Exception:
            pass


def create(kind, cfg, speed, log):
    return MagicianDobot(cfg, speed, log) if kind == "real" else MockDobot(cfg, speed, log)
