#!/usr/bin/env python3
"""
약품 작업 제어기 — 서버에서 준비 작업을 받아 Dobot → 컨베이어 → D435i → SO-ARM 순서로 실행하고 진행을 보고한다.

장비마다 mock(시뮬레이션) / real(실물)을 config.json 의 drivers 에서 고른다 (drivers/ 참고).
전부 mock 이면 표준 라이브러리만 필요. Python 3.10+.

    python3 med_controller.py                         # config.json 그대로
    python3 med_controller.py --speed 2               # mock 동작 2배 빠르게
    python3 med_controller.py --server http://192.168.0.10:8080
    python3 med_controller.py --config my.json

실행 중 키보드 명령 (Enter):
    status          현재 상태
    fail STEP       다음에 실행되는 STEP 단계에서 실패 시뮬레이션 (진행 중인 작업 포함) (picking | conveying | arrived | placing)
    estop           비상정지 토글 (estop 중에는 서버가 작업을 주지 않음)
    q               종료

규칙 (서버·약품 담당 결정):
  - heartbeat 2초. 응답에 작업이 오면 job_id 로 중복 실행을 막고 실행한다.
  - 첫 job-event(picking started)가 곧 작업 수신 확인이다. 그 전까지 서버는 같은 작업을 계속 준다.
  - 단계마다 started → succeeded / failed 를 보고한다. event_seq 는 작업 안에서 1부터.
  - 실패하면 그 작업은 끝. 자동 재실행하지 않는다(실제 적재 상태를 사람이 확인한 뒤 새 작업으로).
"""

import argparse
import json
import os
import sys
import queue
import secrets
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

from drivers import ConfigMissing, StepFailed
from drivers.station import Station

STEPS = ["picking", "conveying", "arrived", "placing", "done"]


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def log(tag: str, msg: str) -> None:
    print(f"{datetime.now():%H:%M:%S} [{tag:<9}] {msg}", flush=True)


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
class Http:
    def __init__(self, base_url: str, token: str, timeout: float = 3.0):
        self.base = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def post(self, path: str, body: dict):
        req = urllib.request.Request(
            self.base + path, data=json.dumps(body).encode(), method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.token}"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"null")
            except ValueError:
                return e.code, None
        except Exception as e:  # 연결 실패·응답 도중 끊김 모두 일시 실패
            return None, f"{type(e).__name__}: {e}"


# ---------------------------------------------------------------------------
# 제어기
# ---------------------------------------------------------------------------
class Controller:
    def __init__(self, args):
        self.args = args
        self.http = Http(args.server, args.token)
        self.station = Station(args.cfg, args.speed, log)
        self.device_id = args.device_id
        self.boot_id = secrets.token_hex(2)
        self.seq = 0
        self.lock = threading.Lock()
        self.running = True
        self.state = "idle"            # idle | busy | error | estop
        self.current_job = None
        self.seen_jobs = set()          # 같은 job_id 중복 실행 금지
        self.outbox = queue.Queue()     # 진행 보고는 순서대로, 성공할 때까지 재시도

    # ----------------------------------------------------------- heartbeat
    def heartbeat_loop(self):
        failures = 0
        while self.running:
            try:
                with self.lock:
                    self.seq += 1
                    body = {
                        "device_id": self.device_id, "boot_id": self.boot_id, "seq": self.seq, "ts": now_iso(),
                        "state": self.state, "current_job_id": self.current_job,
                        "adapter": self.station.adapter, "devices": self.station.devices(),
                    }
                status, resp = self.http.post("/api/medication/heartbeat", body)
                if status == 200 and isinstance(resp, dict):
                    if failures:
                        log("heartbeat", f"복구 — {failures}회 실패 뒤 다시 연결됨")
                        failures = 0
                    if resp.get("command") == "prepare_medication":
                        self.accept_job(resp)
                else:
                    failures += 1
                    if failures <= 3 or failures % 10 == 0:
                        log("heartbeat", f"실패 {failures}회째 status={status} {resp}")
            except Exception as e:
                failures += 1
                log("heartbeat", f"예외 {type(e).__name__}: {e}")
            time.sleep(self.args.interval)

    def accept_job(self, job: dict):
        with self.lock:
            if job["job_id"] in self.seen_jobs or self.state != "idle":
                return
            self.seen_jobs.add(job["job_id"])
            self.state = "busy"
            self.current_job = job["job_id"]
        threading.Thread(target=self.run_job, args=(job,), daemon=True).start()

    # ---------------------------------------------------------------- job
    def run_job(self, job: dict):
        job_id = job["job_id"]
        item = job["items"][0]
        med, slot, dest = item["medication_id"], item["storage_slot"], job["destination"]
        log("job", f"수신 {job_id}: {med} x{item.get('quantity', 1)} (슬롯 {slot}) → {dest}")
        seq = 0

        def report(step, status, error=None, detail=None):
            nonlocal seq
            seq += 1
            self.outbox.put({"job_id": job_id, "event_seq": seq, "ts": now_iso(), "step": step,
                             "status": status, "error": error, "detail": detail})

        step = "picking"
        try:
            report("picking", "started")                 # = 작업 수신 확인
            self.station.pick(slot, med)
            report("picking", "succeeded")

            step = "conveying"
            report("conveying", "started")
            self.station.convey()
            report("conveying", "succeeded")

            step = "arrived"
            detail = self.station.check_arrival(med)
            report("arrived", "succeeded", detail=detail)

            step = "placing"
            report("placing", "started")
            self.station.place(med, dest)
            report("placing", "succeeded")

            report("done", "succeeded")
            log("job", f"완료 {job_id} — {dest} 에 {med} 준비됨")
        except StepFailed as e:
            self.station.safe_stop()
            report(step, "failed", error=e.args[0])
            log("job", f"실패 {job_id} {step}: {e.args[0]} — 자동 재실행하지 않음. 적재 상태를 확인하세요")
        except Exception as e:
            self.station.safe_stop()
            report(step, "failed", error=f"controller_error:{type(e).__name__}")
            log("job", f"예외 {job_id} {step}: {e}")
        finally:
            with self.lock:
                self.current_job = None
                if self.state == "busy":
                    self.state = "idle"

    def outbox_loop(self):
        while self.running:
            try:
                ev = self.outbox.get(timeout=0.5)
            except queue.Empty:
                continue
            attempt = 0
            while self.running:
                status, resp = self.http.post("/api/medication/job-events", ev)
                label = f"{ev['job_id']} #{ev['event_seq']} {ev['step']} {ev['status']}"
                if status == 200:
                    log("report", f"OK  {label}")
                    break
                if status in (400, 401, 403, 404, 409):
                    log("report", f"실패 {status} {label} — 재시도 안 함: {resp}")
                    break
                attempt += 1
                delay = min(0.5 * 2 ** attempt, 5.0)
                log("report", f"재시도 {status} {label} — {delay:.1f}초 뒤")
                time.sleep(delay)

    # -------------------------------------------------------------- input
    def handle_input(self, line: str):
        parts = line.split()
        if not parts:
            return
        cmd = parts[0].lower()
        if cmd == "fail" and len(parts) > 1 and parts[1] in STEPS[:4]:
            self.station.fail_at = parts[1]
            log("test", f"다음에 실행되는 {parts[1]} 단계에서 실패시킴")
        elif cmd == "estop":
            with self.lock:
                if self.state == "estop":
                    self.state = "idle"
                elif self.state == "idle":
                    self.state = "estop"
                else:
                    log("test", "작업 중에는 Mock 에서 estop 을 걸 수 없음")
                    return
            log("test", f"state={self.state}")
        elif cmd == "status":
            log("status", f"state={self.state} job={self.current_job} boot={self.boot_id} seq={self.seq} "
                          f"adapter={self.station.adapter} devices={self.station.devices()} outbox={self.outbox.qsize()}")
        elif cmd in ("q", "quit", "exit"):
            self.running = False
        else:
            print("명령: status | fail picking|conveying|arrived|placing | estop | q")

    def run(self):
        log("start", f"device={self.device_id} boot={self.boot_id} adapter={self.station.adapter} "
                     f"server={self.args.server} — 'help' 로 명령 보기")
        threading.Thread(target=self.heartbeat_loop, daemon=True).start()
        threading.Thread(target=self.outbox_loop, daemon=True).start()
        try:
            while self.running:
                self.handle_input(input())
        except KeyboardInterrupt:
            pass
        except EOFError:
            try:
                while self.running:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass
        self.running = False
        self.station.safe_stop()
        self.station.close()
        log("stop", "종료")


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    p = argparse.ArgumentParser(description="약품 작업 제어기")
    p.add_argument("--config", default=os.path.join(here, "config.json"))
    p.add_argument("--server", help="config 의 server 대신")
    p.add_argument("--token", help="config 의 token 대신")
    p.add_argument("--device-id", help="config 의 device_id 대신")
    p.add_argument("--interval", type=float, default=2.0, help="heartbeat 주기(초)")
    p.add_argument("--speed", type=float, default=1.0, help="mock 동작 속도 배율")
    args = p.parse_args()
    with open(args.config, encoding="utf-8") as f:
        args.cfg = json.load(f)
    args.server = args.server or args.cfg.get("server", "http://localhost:8080")
    args.token = args.token or args.cfg.get("token", "dev-med-01-token")
    args.device_id = args.device_id or args.cfg.get("device_id", "med-01")
    log("config", f"{args.config} drivers={args.cfg.get('drivers')}")
    try:
        controller = Controller(args)
    except ConfigMissing as e:
        sys.exit(f"[설정 없음] {e}")
    except Exception as e:
        sys.exit(f"[장비 연결 실패] {type(e).__name__}: {e}")
    controller.run()


if __name__ == "__main__":
    main()
