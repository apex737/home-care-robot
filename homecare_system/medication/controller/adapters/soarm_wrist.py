"""SO-ARM 어댑터 (손목 카메라): 블록은 손목 카메라로 찾아 집고, 컨베이어에는 저장한 고정 자세로 놓는다.

집기는 so101-mobile-pick v2 코드 그대로 (medication/soarm_wrist/, 단계 스크립트 m1~m5로 보정):
  보는 자세 → 사진 → (못 찾으면 팬만 돌려 둘러보기) → 블록을 화면 가운데로 다시 보기 → 블록 위
  → 수직으로 내려가 쥐기 → 들어 올려 보는 자세로 (자세 사이 이동은 충돌 검사한 관절 경로)
약 → 색: devices.yaml soarm.colors (MED_A: red …). storage_slot은 기록용 (블록은 보는 자세 화면·둘러보기 범위 안 어디든).
놓기: config/soarm_poses.yaml 의 conveyor_drop.above → release → 그리퍼 열기 → above → 보는 자세.
home: 보는 자세 (접힌 자세 park에서 시작해도 스스로 펴짐).
결과 → 오류 코드: not_found / missed → soarm_grasp_failed, too_far·그 밖 → soarm_error.
못 찾음·못 잡음은 soarm.pick_attempts 번까지 처음부터 다시 시도 (기본 3번). 그 밖의 실패는 재시도 없음.
"""
from __future__ import annotations

import logging
import sys
import threading
import time
from pathlib import Path

from config import load_yaml, path

from .base import SoArmAdapter, fail, guarded, ok

log = logging.getLogger(__name__)
WRIST_ROOT = Path(__file__).resolve().parents[2] / "soarm_wrist"
JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]
DEFAULT_COLORS = {"MED_A": "red", "MED_B": "yellow"}


def _wrist_import():
    if str(WRIST_ROOT) not in sys.path:
        sys.path.insert(0, str(WRIST_ROOT))
    from robot import tasks as T      # noqa: E402 — soarm_wrist/robot
    from robot import wristcam as WC  # noqa: E402
    return T, WC


class WristSoArm(SoArmAdapter):
    def __init__(self, cfg):
        self.cfg = cfg
        self.tasks = None
        self.poses = {}
        self.stop_ev = threading.Event()
        to = cfg.get("timeout_s") or {}
        self.t_pick, self.t_place = float(to.get("pick", 90)), float(to.get("place", 60))
        self.colors = dict(DEFAULT_COLORS, **(cfg.get("colors") or {}))
        self._state = "unknown"

    def slots(self):
        return list(self.cfg.get("slots") or ["A1", "A2"])

    # ------------------------------------------------------------------ 준비
    @guarded("soarm_error")
    def connect(self):
        T, _ = _wrist_import()
        self.poses = load_yaml(self.cfg.get("poses_file", "config/soarm_poses.yaml"), default={})
        self.stop_ev.clear()
        if self.tasks is None:
            port = self.cfg.get("port")
            if not port or port == "auto":
                from robot.devices import ARM_PORT as port
            cam = self.cfg.get("wrist_cam")
            if not cam:
                from robot.devices import WRIST_CAM as cam
            if not path(self.cfg.get("calibration", "config/soarm/med_follower_arm.json")).is_file():
                return fail("soarm_error", "새 팔 보정 파일 없음 — tools/soarm_calibrate.py 먼저")
            try:
                self.tasks = T.ArmTasks(port, cam)     # 손목 카메라 보정·보는 자세·접힌 자세 파일을 읽고 팔 연결
            except Exception as e:  # noqa: BLE001
                return fail("soarm_error", f"{e} (soarm_wrist/steps 의 m1~m5 보정 먼저)")
            self.tasks.arm.stop_event = self.stop_ev
        missing = [k for k in ("above", "release") if not (self.poses.get("conveyor_drop") or {}).get(k)]
        self._state = "ok" if not missing else "unknown"
        q = self.tasks.arm.read_deg()
        msg = f"손목 카메라 모드, {self.tasks.arm.port} " + " ".join(f"{k[:5]}={v:.0f}" for k, v in q.items())
        if missing:
            msg += f" — 컨베이어 자세 없음: conveyor_drop.{missing} (tools/measure_pose.py soarm)"
        return ok(msg)

    def _deadline(self, sec):
        self.tasks.deadline = time.monotonic() + sec

    def _pose(self, dotted):
        cur = self.poses
        for k in dotted.split("."):
            cur = (cur or {}).get(k)
        if not cur:
            raise RuntimeError(f"SO-ARM 자세 없음: {dotted} (tools/measure_pose.py soarm {dotted})")
        return {j: float(cur[j]) for j in JOINTS}

    def _lifted(self, q, lift):
        """q에서 손끝만 lift(m) 위로 올린 관절값 (어깨·팔꿈치·손목 굽힘 3개로, 손목 방향은 되도록 유지).
        수직 그리퍼 IK는 보는 자세처럼 손목을 많이 굽힌 자세에선 범위를 넘어 안 나옴 → 방향은 조금 기울어도 됨."""
        import numpy as np
        from scipy.optimize import least_squares
        kin, lim = self.tasks.kin, self.tasks.limits
        js = ["shoulder_lift", "elbow_flex", "wrist_flex"]
        p0, R0 = kin.fk([q[j] for j in JOINTS])
        target = np.array(p0) + [0, 0, lift]

        def full(x):
            qq = dict(q)
            qq.update(dict(zip(js, x)))
            return qq

        def res(x):
            p, R = kin.fk([full(x)[j] for j in JOINTS])
            tilt = np.degrees(np.arccos(np.clip(np.dot(R[:, 2], R0[:, 2]), -1, 1)))
            return np.r_[(np.array(p) - target) * 1000, 0.1 * tilt]          # mm, 손목 방향 10°≈1mm

        lo = [lim[j][0] + 6 for j in js]
        hi = [lim[j][1] - 6 for j in js]
        x0 = np.clip([q[j] for j in js], lo, hi)
        sol = least_squares(res, x0, bounds=(lo, hi))
        err = float(np.linalg.norm(sol.fun[:3]))
        if err > 3.0:
            raise RuntimeError(f"{lift*100:.0f}cm 위로 못 올림 (위치 오차 {err:.0f}mm)")
        return full(sol.x)

    def _vertical(self, q, h_from, h_to, step=0.02):
        """q 기준 손끝 높이 h_from → h_to (m) 를 2cm 간격 경유점으로 (관절 보간 한 번이면 비스듬히 움직임)."""
        import numpy as np
        n = max(1, int(np.ceil(abs(h_to - h_from) / step)))
        return [self._lifted(q, h_from + (h_to - h_from) * k / n) if abs(h_from + (h_to - h_from) * k / n) > 1e-6
                else dict(q) for k in range(1, n + 1)]

    def _via_lift(self, q_to, name, last_tol=None):
        """지금 자세 → 손끝을 travel_lift_m 위로 (수직) → 높은 곳끼리 관절 경로(충돌 검사) → 목표 위 arrive_lift_m
        → 수직으로 내려가 목표 자세. 12/22: 관절 경로로 바로 가면 낮게 지나가며 긁음.
        올릴 수 없으면 높이를 줄이고, 그래도 안 되면 예전처럼 관절 경로."""
        from robot import park as P
        from robot.motion import PASS_TOL, TRAVEL_TOL
        t = self.tasks
        t._check(f"{name} (들어 올려 이동)")
        q0 = t.arm.read_deg()
        plan = None
        up = float(self.cfg.get("travel_lift_m", 0.08))
        dn = float(self.cfg.get("arrive_lift_m", 0.05))
        for k in (1.0, 0.75, 0.5):
            try:
                w_up = self._vertical(q0, 0.0, up * k)                          # 출발: 수직으로 올라감
                w_dn = self._vertical(q_to, dn * k, 0.0)                        # 도착: 위에서 수직으로 내려감
                top = self._lifted(q_to, dn * k)
                plan = (k, w_up, P.plan(t.kin, w_up[-1], top), w_dn)            # 높은 곳끼리 (충돌 검사)
                break
            except Exception as e:  # noqa: BLE001
                log.info("들어 올려 이동 (%.0f%%) 불가: %s", k * 100, e)
        if plan is None:
            log.warning("%s: 들어 올리는 경로가 없어 관절 경로로", name)
            t._goto_joint(q_to, name, last_tol=last_tol)
            return
        k, w_up, w_mid, w_dn = plan
        log.info("%s: %.0fcm 올라가 이동 → 목표 위 %.0fcm에서 내려감", name, up * k * 100, dn * k * 100)
        path = w_up + w_mid + w_dn[:-1]
        for q in path:
            t._check()
            r = t.arm.move_deg(q, correct=False, result_tol=TRAVEL_TOL, pass_tol=PASS_TOL)
            if not r.status.startswith("도착"):
                raise RuntimeError(f"{name}: {r.status}")
        t._check()
        r = t.arm.move_deg(q_to, result_tol=last_tol)                           # 마지막은 저장한 관절값 그대로
        if not r.status.startswith("도착"):
            raise RuntimeError(f"{name}: {r.status}")
        t.pose = name

    # ------------------------------------------------------------------ 동작
    @guarded("soarm_error")
    def home(self):
        self.stop_ev.clear()
        self._deadline(self.t_place)
        try:
            self.tasks.ready()              # 토크 ON(필요하면) → 보는 자세
        finally:
            self.tasks.deadline = None
        self._state = "ok"
        return ok("보는 자세")

    @guarded("soarm_error")
    def pick_from_slot(self, slot, medication_id=None):
        color = self.colors.get(medication_id) if medication_id else None
        if color is None:
            return fail("soarm_error", f"약 {medication_id}의 블록 색이 없음 — devices.yaml soarm.colors")
        self.stop_ev.clear()
        tries = max(1, int(self.cfg.get("pick_attempts", 3)))   # 12/22: 못 찾음·못 잡음이면 처음부터 다시 (총 3번)
        for n in range(1, tries + 1):
            self._deadline(self.t_pick)
            try:
                r = self.tasks.pick(color)  # 보는 자세에서 찾기 → (팬 돌려 둘러보기) → 집기 → 보는 자세
            finally:
                self.tasks.deadline = None
            if r.get("result") not in ("not_found", "missed") or n == tries:
                break
            log.warning("%s 블록 %s — 다시 시도 (%d/%d)", color, r.get("result"), n + 1, tries)
        res = r.get("result")
        detail = {k: v for k, v in r.items() if k in ("arm_xy_m", "gripper_pct", "dist_m", "reason")}
        detail["color"] = color
        detail["attempts"] = n
        if res == "picked":
            return ok(f"{color} 블록 집음", **detail)
        if res == "not_found":
            return fail("soarm_grasp_failed", f"{color} 블록을 손목 카메라로 못 찾음", **detail)
        if res == "missed":
            return fail("soarm_grasp_failed", f"{color} 블록을 못 잡음 (그리퍼 {r.get('gripper_pct')}%)", **detail)
        return fail("soarm_error", f"{color} 블록을 집을 수 없음: {r.get('reason', res)}", **detail)

    @guarded("soarm_error")
    def goto(self, dotted):
        """자세 확인용: look / park / soarm_poses.yaml 의 자세 (예: conveyor_drop.above) 로 충돌 검사 경로 이동."""
        t = self.tasks
        t._stop.clear()
        if not t._torque_is_on():
            t.ready()
        q = {"look": t.look_q, "park": t.park_q}.get(dotted) or self._pose(dotted)
        self._deadline(self.t_place)
        try:
            if dotted == "park":
                t._goto_joint(q, dotted)
            else:
                self._via_lift(q, dotted)
        finally:
            t.deadline = None
        return ok(dotted)

    @guarded("soarm_error")
    def place_on_conveyor(self):
        T, WC = _wrist_import()
        t = self.tasks
        if not t.holding:
            return fail("soarm_error", "손에 블록 없음")
        above, release = self._pose("conveyor_drop.above"), self._pose("conveyor_drop.release")
        self.stop_ev.clear()
        self._deadline(self.t_place)
        try:
            self._via_lift(above, "conveyor_above")         # 들어 올려 이동 → 컨베이어 위로 수직 하강
            t._check("컨베이어에 내리기")
            r = t.arm.move_deg(release)
            if not r.status.startswith("도착"):
                raise RuntimeError(f"conveyor_drop.release: {r.status}")
            t.arm.gripper_open(float(self.cfg.get("release_pct", T.DROP_OPEN_PCT)))
            time.sleep(0.4)
            t.holding = False
            r = t.arm.move_deg(above)
            if not r.status.startswith("도착"):
                raise RuntimeError(f"conveyor_drop.above: {r.status}")
            t.arm.gripper_open(T.CLOSED_PCT)
            self._via_lift(t.look_q, "look", last_tol=WC.LOOK_TOL_COUNTS)
        finally:
            t.deadline = None
        return ok("컨베이어 시작점에 놓고 보는 자세")

    def stop(self):
        self.stop_ev.set()
        if self.tasks is not None:
            self.tasks.request_stop()

    def close(self):
        if self.tasks is not None:
            try:
                self.tasks.detach()            # 토크 유지 (팔이 떨어지지 않게)
            finally:
                self.tasks = None
