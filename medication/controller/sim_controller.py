#!/usr/bin/env python3
"""
약품 제어기 시뮬레이터 — 「약품 제어기 ↔ 서버 연동 명세」(12/22) 그대로 서버와 통신한다. 장비는 움직이지 않는다.
실제 제어기 없이 서버·관제 화면을 시험하는 용도. 표준 라이브러리만 사용 (Python 3.10+).

    python3 sim_controller.py                              # http://localhost:8080, med-01
    python3 sim_controller.py --server http://192.168.0.10:8080 --speed 5

키보드 명령 (Enter):
    fail <code>   다음 작업의 해당 단계에서 실패 (예: fail conveyor_timeout, fail wrong_medication)
    reset         error 상태에서 idle 로 (사람이 약 위치를 정리한 뒤 터미널에서 리셋하는 것)
    status / q    상태 / 종료 (실행 중이면 controller_stopped 로 중단 보고)

단계와 실패 코드 (약 1개마다 picking → conveying → arrived → placing, 마지막에 done):
    picking/soarm      soarm_grasp_failed, soarm_error         (약 50초)
    conveying/conveyor conveyor_error, conveyor_timeout        (약 5초)
    arrived/camera     arrival_not_detected, wrong_medication
    placing/dobot      robot_not_ready(자동: 120초), dobot_grasp_failed, dobot_error
"""

import argparse
import json
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

STEPS = [  # (step, device, 걸리는 시간 초)
    ("picking", "soarm", 50.0),
    ("conveying", "conveyor", 5.0),
    ("arrived", "camera", 2.0),
    ("placing", "dobot", 8.0),
]
FAIL_STEP = {
    "soarm_grasp_failed": "picking", "soarm_error": "picking",
    "conveyor_error": "conveying", "conveyor_timeout": "conveying",
    "arrival_not_detected": "arrived", "wrong_medication": "arrived",
    "robot_not_ready": "placing", "dobot_grasp_failed": "placing", "dobot_error": "placing",
}
KNOWN_MEDS = {"MED_A": "빨강", "MED_B": "노랑"}
SLOTS = {"A1", "A2"}
ROBOT_WAIT = 120.0


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def log(tag, msg):
    print(f"{datetime.now():%H:%M:%S} [{tag:<8}] {msg}", flush=True)


class Aborted(Exception):
    def __init__(self, code):
        self.code = code


class Failed(Exception):
    def __init__(self, code, message):
        self.code, self.message = code, message


class SimController:
    def __init__(self, a):
        self.a = a
        self.lock = threading.Lock()
        self.state = "idle"
        self.job_id = None
        self.seen_jobs = set()
        self.dock_ready = False
        self.dock_at = 0.0
        self.abort_job_id = None
        self.fail_next = None
        self.running = True
        self.seq = 0

    # ---------------------------------------------------------------- HTTP
    def post(self, path, body, timeout):
        req = urllib.request.Request(
            self.a.server.rstrip("/") + path, data=json.dumps(body).encode(), method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.a.token}"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json.loads(r.read().decode() or "null")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(errors="replace")[:300]
        except Exception as e:
            return None, f"{type(e).__name__}: {e}"

    # ----------------------------------------------------------- heartbeat
    def heartbeat_once(self):
        with self.lock:
            body = {"controller_id": self.a.controller_id, "ts": now_iso(), "state": self.state,
                    "current_job_id": self.job_id,
                    "devices": {"soarm": "ok", "conveyor": "ok", "camera": "ok", "dobot": "ok"}}
        status, resp = self.post("/api/medication/heartbeat", body, 3.0)
        if status != 200 or not isinstance(resp, dict):
            log("heartbeat", f"실패 {status} {resp}")
            return
        with self.lock:
            ready = bool(resp.get("robot_dock_ready"))
            if ready != self.dock_ready:
                log("heartbeat", f"robot_dock_ready = {ready}")
            self.dock_ready, self.dock_at = ready, time.time()
            if resp.get("abort_job_id") != self.abort_job_id and resp.get("abort_job_id"):
                log("heartbeat", f"abort_job_id = {resp['abort_job_id']}")
            self.abort_job_id = resp.get("abort_job_id")
            job = resp.get("job")
            if job and self.state == "idle" and job.get("job_id") not in self.seen_jobs:
                if job.get("job_id") == self.abort_job_id:
                    log("job", f"{job.get('job_id')} 는 중단 요청 대상이라 시작하지 않음")
                    return
                self.seen_jobs.add(job.get("job_id"))
                self.state, self.job_id = "running", job.get("job_id")
                threading.Thread(target=self.run_job, args=(job,), daemon=True).start()

    def heartbeat_loop(self):
        while self.running:
            try:
                self.heartbeat_once()
            except Exception as e:
                log("heartbeat", f"예외 {e}")
            time.sleep(2.0)

    # ---------------------------------------------------------------- job
    def send_event(self, job_id, ev):
        """200 받을 때까지 재시도. 409·그 밖 4xx 는 Failed."""
        delay = 0.5
        while True:
            status, resp = self.post("/api/medication/job-events", ev, 3.0)
            if status == 200:
                err = f" error={ev['error']['code']}" if ev.get("error") else ""
                log("event", f"OK #{ev['event_seq']} {ev['step']}/{ev['status']}{err}")
                return
            if status is None or status >= 500 or status in (408, 429):
                log("event", f"재시도 {status} #{ev['event_seq']} — {delay:.1f}초 뒤")
                time.sleep(delay)
                delay = min(delay * 2, 5.0)
                continue
            raise Failed("server_rejected", f"{status} {resp}")

    def wait(self, sec, job_id):
        """물리 동작 시간. 중단 요청이 와도 지금 동작은 끝까지 한다(명세). 다음 단계 시작 전에 aborted."""
        end = time.time() + sec / self.a.speed
        while time.time() < end:
            if not self.running:
                raise Aborted("controller_stopped")
            time.sleep(0.1)

    def fresh_dock_ready(self):
        if time.time() - self.dock_at > 5.0:
            self.heartbeat_once()
        return self.dock_ready

    def run_job(self, job):
        job_id = job.get("job_id")
        seq = 0
        last = {"item_index": None, "unit_index": None, "step": "picking", "device": "soarm"}

        def ev(step, device, status, item=None, unit=None, detail=None, error=None):
            nonlocal seq
            seq += 1
            self.send_event(job_id, {
                "job_id": job_id, "event_seq": seq, "item_index": item, "unit_index": unit,
                "step": step, "device": device, "status": status, "detail": detail or {},
                "error": error, "ts": now_iso()})

        fail = self.fail_next
        self.fail_next = None
        log("job", f"시작 {job_id} items={job.get('items')}")
        try:
            problem = self.validate(job)
            if problem:
                ev("picking", "soarm", "failed", 0, 0, error={"code": "invalid_job", "message": problem})
                raise Failed("invalid_job", problem)
            units = 0
            for ii, item in enumerate(job["items"]):
                for ui in range(item["quantity"]):
                    for step, device, secs in STEPS:
                        last.update(item_index=ii, unit_index=ui, step=step, device=device)
                        if self.abort_job_id == job_id:
                            raise Aborted("aborted")
                        detail = {"storage_slot": item["storage_slot"]} if step == "picking" else {}
                        ev(step, device, "started", ii, ui, detail)
                        if step == "placing":
                            self.wait_robot(job_id)
                        if fail and FAIL_STEP.get(fail) == step:
                            d = {"detected_medication_id": "MED_X", "confidence": 0.9} if fail == "wrong_medication" else {}
                            ev(step, device, "failed", ii, ui, d, {"code": fail, "message": "시뮬레이터 실패 주입"})
                            raise Failed(fail, "시뮬레이터 실패 주입")
                        self.wait(secs, job_id)
                        done = {"seconds": round(secs / self.a.speed, 1)}
                        if step == "arrived":
                            done = {"detected_medication_id": item["medication_id"], "confidence": 0.93}
                        ev(step, device, "completed", ii, ui, done)
                    units += 1
            ev("done", None, "completed", None, None, {"units": units})
            log("job", f"완료 {job_id} ({units}개)")
            with self.lock:
                self.state, self.job_id = "idle", None
        except Aborted as e:
            try:
                ev(last["step"], last["device"], "aborted", last["item_index"], last["unit_index"],
                   error={"code": e.code, "message": "중단 요청" if e.code == "aborted" else "제어기 종료"})
            except Failed:
                pass
            self.to_error(f"중단 {job_id} ({e.code})")
        except Failed as e:
            self.to_error(f"실패 {job_id} {e.code}: {e.message}")

    def wait_robot(self, job_id):
        if self.fresh_dock_ready():
            return
        with self.lock:
            self.state = "waiting_robot"
        log("job", "터틀봇 적재 대기 (robot_dock_ready=false, 최대 120초)")
        end = time.time() + ROBOT_WAIT / self.a.speed
        while time.time() < end:
            if self.abort_job_id == job_id:
                raise Aborted("aborted")
            if self.fresh_dock_ready():
                with self.lock:
                    self.state = "running"
                return
            time.sleep(0.5)
        raise Failed("robot_not_ready", "120초 안에 터틀봇이 오지 않음")

    def validate(self, job):
        if job.get("command") != "prepare_medication":
            return f"command={job.get('command')}"
        if job.get("destination") not in (None, "robot_basket"):
            return f"destination={job.get('destination')}"
        items = job.get("items") or []
        if not items:
            return "items 없음"
        for it in items:
            if it.get("medication_id") not in KNOWN_MEDS:
                return f"모르는 약 {it.get('medication_id')}"
            if not isinstance(it.get("quantity"), int) or it["quantity"] < 1:
                return f"quantity={it.get('quantity')}"
            if it.get("storage_slot") not in SLOTS:
                return f"storage_slot={it.get('storage_slot')}"
        return None

    def to_error(self, msg):
        log("job", f"{msg} → error 상태 (reset 입력 전까지 새 작업 안 받음)")
        with self.lock:
            self.state, self.job_id = "error", None

    # ---------------------------------------------------------------- run
    def run(self):
        log("start", f"controller={self.a.controller_id} server={self.a.server} speed={self.a.speed}")
        threading.Thread(target=self.heartbeat_loop, daemon=True).start()
        try:
            while self.running:
                parts = input().split()
                if not parts:
                    continue
                if parts[0] == "fail" and len(parts) > 1 and parts[1] in FAIL_STEP:
                    self.fail_next = parts[1]
                    log("test", f"다음 작업 {FAIL_STEP[parts[1]]} 단계에서 {parts[1]}")
                elif parts[0] == "reset":
                    with self.lock:
                        if self.state == "error":
                            self.state = "idle"
                    log("test", f"state={self.state}")
                elif parts[0] == "status":
                    log("status", f"state={self.state} job={self.job_id} dock_ready={self.dock_ready} "
                                  f"abort={self.abort_job_id}")
                elif parts[0] in ("q", "quit"):
                    break
                else:
                    print(__doc__.split("키보드 명령 (Enter):")[1])
        except (KeyboardInterrupt, EOFError):
            pass
        self.running = False
        time.sleep(0.5)
        log("stop", "종료")


def main():
    p = argparse.ArgumentParser(description="약품 제어기 시뮬레이터 (12/22 명세)")
    p.add_argument("--server", default="http://localhost:8080")
    p.add_argument("--token", default="dev-med-01-token")
    p.add_argument("--controller-id", default="med-01")
    p.add_argument("--speed", type=float, default=1.0, help="동작 시간 배율 (5 면 SO-ARM 50초 → 10초)")
    SimController(p.parse_args()).run()


if __name__ == "__main__":
    main()
