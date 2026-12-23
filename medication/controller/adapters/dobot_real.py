"""Dobot 어댑터: 컨베이어 끝단에서 흡착으로 집기 → 터틀봇 바구니에 놓기.

자세 파일 (config/dobot_poses.yaml, tools/measure_pose.py dobot 으로 저장):
    home:          [x, y, z, r]     대기 자세
    conveyor_end:  [x, y, z, r]     약 윗면에 흡착컵이 닿는 높이
    basket:        [x, y, z, r]     바구니 안에서 놓는 높이
    via_to_basket: [[x,y,z,r], ...] (선택) 끝단 → 바구니 사이 경유점
동작:
    pick: (위로) → conveyor_end + lift 위 (MOVJ) → conveyor_end (MOVL 하강) → 흡착 ON → 대기 → 위로 (MOVL)
    place: via → basket + lift 위 (MOVJ) → basket (MOVL) → 흡착 OFF → 대기 → 위로 (MOVL) → home (MOVJ)
흡착은 실제로 잡았는지 알 수 없다 → job_runner가 집은 뒤 D435i로 끝단이 비었는지 확인한다.
"""
from __future__ import annotations

import glob
import logging
import time

from config import load_yaml

from .base import DobotAdapter, fail, guarded, ok

log = logging.getLogger(__name__)


def find_port(spec):
    if spec and spec != "auto":
        return spec
    for pat in ("/dev/serial/by-id/*Silicon_Labs*", "/dev/serial/by-id/*CP210*", "/dev/ttyUSB0"):
        hits = sorted(glob.glob(pat))
        if hits:
            return hits[0]
    raise FileNotFoundError("Dobot 포트를 찾지 못함 (ls /dev/serial/by-id). devices.yaml dobot.port에 직접 적기")


class RealDobot(DobotAdapter):
    def __init__(self, cfg):
        self.cfg = cfg
        self.bot = None
        self.poses = {}
        self.lift = float(cfg.get("lift_mm", 50))
        self.timeout = float(cfg.get("move_timeout_s", 30))
        self._state = "unknown"

    # ------------------------------------------------------------------ 준비
    def _load_poses(self):
        self.poses = load_yaml(self.cfg.get("poses_file", "config/dobot_poses.yaml"), default={})
        missing = [k for k in ("home", "conveyor_end", "basket") if not self.poses.get(k)]
        return missing

    @guarded("dobot_error")
    def connect(self):
        from drivers.dobot_magician import Magician
        missing = self._load_poses()
        if self.bot is None:
            port = find_port(self.cfg.get("port", "auto"))
            ws = self.cfg.get("workspace_mm")
            kw = {"joint_limits": tuple(tuple(v) for v in self.cfg["joint_limits"])} if self.cfg.get("joint_limits") else {}
            self.bot = Magician(port, workspace=ws, **kw)
        self.bot.stop_event.clear()
        self.bot.faulted = False               # 리셋 = 사람이 확인했다는 뜻
        self.bot.buffer.clear()
        self.bot.serial.reset_input_buffer()
        al = self.bot.alarms()
        if al:
            self._state = "error"
            return fail("dobot_error", f"Dobot 알람 {al} — 해제 후 다시")
        self.bot.set_speed(float(self.cfg.get("speed_mm_s", 60)), float(self.cfg.get("accel_mm_s2", 60)),
                           float(self.cfg.get("joint_speed_deg_s", 60)), float(self.cfg.get("joint_accel_deg_s2", 60)))
        x, y, z, r = self.bot.pose()
        self._state = "ok" if not missing else "unknown"
        msg = f"{self.bot.port} 현재 ({x:.0f},{y:.0f},{z:.0f},{r:.0f}) 끝장치={self._tool()} 쥠={'ON' if self._holding() else 'OFF'}"
        if missing:
            msg += f" — 자세 없음: {missing} (tools/measure_pose.py dobot)"
        return ok(msg)

    # 끝장치: suction(흡착컵, 명령 62) 또는 gripper(공압 집게, 명령 63). devices.yaml dobot.end_effector
    def _tool(self):
        return self.cfg.get("end_effector", "suction")

    def _holding(self):
        if self._tool() == "gripper":
            enabled, grip = self.bot.gripper_state()
            return enabled and grip
        return self.bot.suction_state()

    def _grab(self):
        if self._tool() == "gripper":
            self.bot.gripper("close")
        else:
            self.bot.suction(True)

    def _prepare(self):
        """집기 전: 집게면 벌려 둔다 (흡착컵은 할 일 없음)."""
        if self._tool() == "gripper":
            self.bot.gripper("open")
            time.sleep(float(self.cfg.get("release_settle_s", 0.6)))

    def _release(self):
        if self._tool() == "gripper":
            self.bot.gripper("open")
            time.sleep(float(self.cfg.get("release_settle_s", 0.6)))
            self.bot.gripper("off")
        else:
            self.bot.suction(False)
            time.sleep(float(self.cfg.get("release_settle_s", 0.6)))

    def _need(self, *names):
        missing = [n for n in names if not self.poses.get(n)]
        if missing:
            raise RuntimeError(f"Dobot 자세 없음: {missing} (tools/measure_pose.py dobot <이름>)")
        return [list(map(float, self.poses[n])) for n in names]

    def _above(self, p):
        return [p[0], p[1], p[2] + self.lift, p[3]]

    def _up_from_here(self):
        """지금 위치에서 수직으로 lift만큼 (안전 높이 확보). 이미 home 높이보다 높으면 생략."""
        from drivers.dobot_magician import MODE_MOVL
        x, y, z, r = self.bot.pose()
        home_z = float(self.poses["home"][2]) if self.poses.get("home") else z
        target_z = max(z, min(z + self.lift, max(home_z, z)))
        if target_z - z > 2:
            self.bot.move((x, y, target_z, r), MODE_MOVL, self.timeout)

    # ------------------------------------------------------------------ 동작
    @guarded("dobot_error")
    def home(self):
        from drivers.dobot_magician import MODE_MOVJ
        (home,) = self._need("home")
        self._up_from_here()
        self.bot.move(home, MODE_MOVJ, self.timeout)
        self._state = "ok"
        return ok("홈")

    @guarded("dobot_error")
    def pick_from_conveyor_end(self, offset_mm=(0.0, 0.0)):
        """끝단 위 → 수직으로 내려가 흡착 → 위로. offset_mm = 저장한 conveyor_end에서 (dx, dy) — 재시도용."""
        from drivers.dobot_magician import MODE_MOVJ, MODE_MOVL
        (p,) = self._need("conveyor_end")
        dx, dy = (float(v) for v in offset_mm)
        p = [p[0] + dx, p[1] + dy, p[2], p[3]]
        if self._holding():
            return fail("dobot_error", "흡착/집게가 이미 쥔 상태 — 무언가 들고 있는지 확인")
        self.bot.move(self._above(p), MODE_MOVJ, self.timeout)
        self._prepare()
        press = float(self.cfg.get("pick_press_mm", 0))
        self.bot.move([p[0], p[1], p[2] - press, p[3]], MODE_MOVL, self.timeout)   # 컵이 눌려야 밀착됨
        self._grab()
        time.sleep(float(self.cfg.get("suction_settle_s", 0.6)))
        self.bot.move(self._above(p), MODE_MOVL, self.timeout)
        return ok("끝단에서 흡착 (실제로 잡혔는지는 카메라가 확인)"
                  + (f" — 위치 보정 ({dx:+.0f}, {dy:+.0f})mm" if dx or dy else ""))

    @guarded("dobot_error")
    def release(self):
        """흡착 끄기 / 집게 열고 끄기 — 집기 실패로 빈 컵이 계속 빨아들일 때 (펌프 소리)."""
        self._release()
        return ok("흡착 끔" if self._tool() == "suction" else "집게 열고 끔")

    @guarded("dobot_error")
    def place_into_robot_basket(self):
        from drivers.dobot_magician import MODE_MOVJ, MODE_MOVL
        basket, home = self._need("basket", "home")
        for via in self.poses.get("via_to_basket") or []:
            self.bot.move(list(map(float, via)), MODE_MOVJ, self.timeout)
        self.bot.move(self._above(basket), MODE_MOVJ, self.timeout)
        self.bot.move(basket, MODE_MOVL, self.timeout)
        self._release()
        self.bot.move(self._above(basket), MODE_MOVL, self.timeout)
        for via in reversed(self.poses.get("via_to_basket") or []):
            self.bot.move(list(map(float, via)), MODE_MOVJ, self.timeout)
        self.bot.move(home, MODE_MOVJ, self.timeout)
        return ok("바구니에 놓고 홈")

    def stop(self):
        if self.bot is not None:
            self.bot.stop()

    def close(self):
        if self.bot is not None:
            self.bot.close()
            self.bot = None
