"""SO-ARM101 — 컨베이어 끝에서 모형 약을 집어 분류함에 놓는다.

Real 은 so101-mobile-pick 의 arm_cli.py 를 subprocess 로 그대로 호출한다(그 저장소의 venv 파이썬으로).
  arm_cli.py pick --color red   → 손목 카메라로 찾아 집고 운반 자세로 듦  {"result": "picked", ...}
  arm_cli.py place              → 내려놓는 자세에서 놓고 접음            {"result": "placed", ...}
분류함이 여러 개면 arm_cli 에 자세 이름 옵션이 필요하다(지금은 place 자세 하나).
"""
import json
import os
import subprocess
import time

from . import StepFailed, require

PICK_FAIL = {"not_found": "arm_not_found", "too_far": "arm_too_far", "missed": "arm_missed"}


class MockSoArm:
    name = "mock"

    def __init__(self, cfg, speed=1.0, log=print):
        self.speed = speed
        self.log = log

    def health(self):
        return "ok"

    def pick(self, color):
        self.log("so_arm", f"[mock] 손목 카메라로 {color} 찾기 → 집기")
        time.sleep(1.5 / self.speed)

    def place(self, destination):
        self.log("so_arm", f"[mock] {destination} 에 놓기 → 접힌 자세")
        time.sleep(1.5 / self.speed)

    def close(self):
        pass


class CliSoArm:
    name = "real"

    def __init__(self, cfg, speed=1.0, log=print):
        self.log = log
        self.python = os.path.expanduser(require(cfg.get("python"), "so_arm.python"))
        self.cli = os.path.expanduser(require(cfg.get("cli"), "so_arm.cli"))
        self.timeout = float(cfg.get("timeout_s", 150))
        self.retries = int(cfg.get("pick_retries", 2))
        for p in (self.python, self.cli):
            if not os.path.exists(p):
                raise RuntimeError(f"SO-ARM 경로가 없습니다: {p}")
        st = self._run("status")
        self.log("so_arm", f"연결 확인 holding={st.get('holding')} pose={st.get('pose')}")

    def _run(self, cmd, *args):
        try:
            p = subprocess.run([self.python, self.cli, cmd, *args], capture_output=True, text=True,
                               timeout=self.timeout, cwd=os.path.dirname(self.cli))
        except subprocess.TimeoutExpired as e:
            raise StepFailed("arm_timeout") from e
        for line in p.stderr.strip().splitlines()[-5:]:      # 진행 로그 마지막 몇 줄
            self.log("so_arm", f"  {line}")
        lines = p.stdout.strip().splitlines()
        if not lines:
            raise StepFailed("arm_no_result")
        return json.loads(lines[-1])

    def health(self):
        return "ok" if os.path.exists(self.cli) else "disconnected"

    def pick(self, color):
        r = self._run("pick", "--color", color, "--retries", str(self.retries))
        self.log("so_arm", f"pick {color} → {r.get('result')} ({r.get('seconds')}s)")
        if r.get("result") == "picked":
            return
        if r.get("result") in PICK_FAIL:
            raise StepFailed(PICK_FAIL[r["result"]])
        raise StepFailed(f"arm_error:{r.get('error', 'unknown')}"[:100])

    def place(self, destination):
        r = self._run("place")
        self.log("so_arm", f"place ({destination}) → {r.get('result')}")
        if r.get("result") != "placed":
            raise StepFailed(f"arm_place_error:{r.get('error', r.get('result'))}"[:100])

    def close(self):
        pass


def create(kind, cfg, speed, log):
    return CliSoArm(cfg, speed, log) if kind == "real" else MockSoArm(cfg, speed, log)
