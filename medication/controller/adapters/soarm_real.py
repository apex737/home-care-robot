"""SO-ARM 어댑터: 저장한 관절 자세 재생으로 슬롯에서 집어 컨베이어 시작점에 놓는다.

모터 통신·안전 감시·그리퍼는 so101-mobile-pick v2 코드(soarm_lib/arm.py) 그대로:
  - EEPROM은 쓰지 않고 RAM 값(속도·가속·토크 제한)만 바꾸며 끝나면 되돌린다.
  - 각도는 새 팔 보정 파일(config/soarm/<이름>.json: 모터 영점 + 직접 잰 min/max) 기준.
    연결할 때 모터 영점이 파일과 다르면 거부 → 다른 팔 파일을 잘못 쓰는 일을 막는다.
  - 이동마다 속도 제한·부하/막힘 감시, 목표가 측정 범위 끝 5° 안이면 거부.

자세 파일 (config/soarm_poses.yaml, tools/measure_pose.py soarm 으로 저장). 값은 관절 각도(도):
    home:          {shoulder_pan: .., shoulder_lift: .., elbow_flex: .., wrist_flex: .., wrist_roll: ..}
    slots:
      A1: {above: {...}, grasp: {...}}       above = 슬롯 위 (약에 안 닿는 높이), grasp = 집는 자세
    conveyor_drop: {above: {...}, release: {...}}
동작:
    pick_from_slot: 그리퍼 열기 → above → grasp → 쥐기(빈손이면 soarm_grasp_failed) → above (들고 멈춤)
    place_on_conveyor: (home 경유) → drop.above → drop.release → 그리퍼 열기 → drop.above → home
자동 재시도 없음. stop()은 이동 감시 루프에서 그 자리에 멈춘다(토크 유지).
"""
from __future__ import annotations

import glob
import logging
import threading
import time
from pathlib import Path

from config import load_yaml, path

from .base import SoArmAdapter, fail, guarded, ok

log = logging.getLogger(__name__)
JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]


def find_port(spec):
    if spec and spec != "auto":
        return spec
    hits = sorted(glob.glob("/dev/serial/by-id/usb-1a86_*"))
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:
        raise RuntimeError(f"1a86 장치가 여러 개: {hits} — devices.yaml soarm.port에 직접 적기")
    return "/dev/ttyACM0"


class SoArmTimeout(RuntimeError):
    pass


class RealSoArm(SoArmAdapter):
    def __init__(self, cfg):
        self.cfg = cfg
        self.arm = None
        self.poses = {}
        self.stop_ev = threading.Event()
        to = cfg.get("timeout_s") or {}
        self.t_pick, self.t_place = float(to.get("pick", 30)), float(to.get("place", 25))
        self._state = "unknown"
        self._deadline = None

    # ------------------------------------------------------------------ 준비
    def slots(self):
        return list((self.poses.get("slots") or {}).keys())

    def _load_poses(self):
        self.poses = load_yaml(self.cfg.get("poses_file", "config/soarm_poses.yaml"), default={})

    @guarded("soarm_error")
    def connect(self):
        from soarm_lib.arm import Arm
        self._load_poses()
        self.stop_ev.clear()
        if self.arm is None:
            calib = path(self.cfg.get("calibration", "config/soarm/med_follower_arm.json"))
            if not calib.is_file():
                return fail("soarm_error", f"새 팔 보정 파일 없음: {calib} — tools/soarm_calibrate.py 먼저")
            port = find_port(self.cfg.get("port", "auto"))
            self.arm = Arm(port, robot_id=Path(calib).stem, calibration=calib,
                           gripper_config=path(self.cfg.get("gripper_file", "config/soarm/gripper.json")))
            self.arm.connect()
            self.arm.stop_event = self.stop_ev
        if self.arm.open_is_high is None:
            return fail("soarm_error", "그리퍼 열림 방향 모름 — tools/soarm_calibrate.py에서 저장")
        self.arm.torque_on()                 # 지금 자세 그대로 유지하며 토크 ON
        self.arm.gripper_torque_on()
        missing = [k for k in ("home", "conveyor_drop") if not self.poses.get(k)] + \
                  ([] if self.slots() else ["slots"])
        self._state = "ok" if not missing else "unknown"
        q = self.arm.read_deg()
        msg = f"{self.arm.port} " + " ".join(f"{k[:5]}={v:.0f}" for k, v in q.items())
        if missing:
            msg += f" — 자세 없음: {missing} (tools/measure_pose.py soarm)"
        return ok(msg)

    # ------------------------------------------------------------------ 이동 도우미
    def _pose(self, dotted):
        cur = self.poses
        for k in dotted.split("."):
            cur = (cur or {}).get(k)
        if not cur:
            raise RuntimeError(f"SO-ARM 자세 없음: {dotted} (tools/measure_pose.py soarm {dotted})")
        return {j: float(cur[j]) for j in JOINTS if j in cur}

    def _check(self):
        if self.stop_ev.is_set():
            raise RuntimeError("stop() 요청")
        if self._deadline is not None and time.monotonic() > self._deadline:
            raise SoArmTimeout("동작 시간 초과")

    def _move(self, dotted):
        self._check()
        target = self._pose(dotted)
        res = self.arm.move_deg(target)
        if res.status.startswith("정지"):
            raise RuntimeError(f"{dotted} 이동 중 정지: {res.status}")
        if not res.status.startswith("도착"):
            log.warning("%s: %s", dotted, res.status)
        log.info("SO-ARM → %s (%.1fs)", dotted, res.seconds)

    def _run(self, timeout, fn):
        """시간 제한 안에서 fn 실행. 넘으면 그 자리 정지 → soarm_error."""
        self._deadline = time.monotonic() + timeout
        try:
            return fn()
        except SoArmTimeout:
            self.arm.hold()
            return fail("soarm_error", f"{timeout:.0f}초 시간 초과 — 그 자리에서 정지")
        finally:
            self._deadline = None

    # ------------------------------------------------------------------ 동작
    @guarded("soarm_error")
    def goto(self, dotted):
        """저장한 자세 하나로 이동 (자세 확인용)."""
        def do():
            self._move(dotted)
            return ok(dotted)
        return self._run(self.t_place, do)

    @guarded("soarm_error")
    def home(self):
        def do():
            self._move("home")
            return ok("홈")
        return self._run(self.t_place, do)

    @guarded("soarm_error")
    def pick_from_slot(self, slot, medication_id=None):
        def do():
            self._check()
            self.arm.gripper_open(float(self.cfg.get("open_pct", 55)))
            self._move(f"slots.{slot}.above")
            self._move(f"slots.{slot}.grasp")
            got, pct = self.arm.grip()
            if not got:
                self._move(f"slots.{slot}.above")
                return fail("soarm_grasp_failed", f"슬롯 {slot}에서 빈손 (그리퍼가 끝까지 닫힘, {pct:.0f}%)")
            self._move(f"slots.{slot}.above")
            return ok(f"{slot}에서 집음", gripper_pct=round(pct, 1))
        return self._run(self.t_pick, do)

    @guarded("soarm_error")
    def place_on_conveyor(self):
        def do():
            if self.cfg.get("via_home", True):
                self._move("home")
            self._move("conveyor_drop.above")
            self._move("conveyor_drop.release")
            self.arm.gripper_open(float(self.cfg.get("release_pct", 45)))
            time.sleep(0.3)
            self._move("conveyor_drop.above")
            self._move("home")
            return ok("컨베이어 시작점에 놓고 홈")
        return self._run(self.t_place, do)

    def stop(self):
        self.stop_ev.set()

    def close(self):
        if self.arm is not None:
            try:
                self.arm.close(disable_torque=False)    # 토크 유지 (팔이 떨어지지 않게). 끌 땐 팔을 받치고 직접
            finally:
                self.arm = None
