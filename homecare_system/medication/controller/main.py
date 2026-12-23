"""약품 제어기.

서버 모드 (기본):
    python main.py                       # config/devices.yaml
    python main.py --server http://127.0.0.1:8080    # 가짜 서버(tools/fake_server.py)로
    - 2초마다 heartbeat, 응답의 job을 받아 실행 (job_id 중복은 무시)
    - 상태: idle → running → (waiting_robot) → idle.  실패·중단이면 error → 터미널에서 r + Enter로 리셋
    - 터미널 명령: r(리셋, error일 때만)  s(상태 출력)  q(종료)

서버 없이 한 사이클:
    python main.py --once --job sample_job.json            # 터틀봇 적재 가능은 항상 true로 가정
    python main.py --once --job sample_job.json --ask-dock  # 적재 직전에 Enter를 눌러야 진행

장비별 mock/real은 devices.yaml의 adapter / adapters 로 정하고, --adapter mock 으로 전부 덮어쓸 수 있다.
Ctrl+C: 모든 장비 stop() 후 종료.
"""
from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from adapters.factory import build                      # noqa: E402
from api_client import ApiClient, ApiError, EventReporter, now_iso   # noqa: E402
from config import load_config, path                    # noqa: E402
from job_runner import JobRunner                       # noqa: E402

log = logging.getLogger("controller")


# ---------------------------------------------------------------------- 서버 연결
class ServerLink:
    """heartbeat 스레드. 최신 응답(job, robot_dock_ready, abort_job_id)을 들고 있다."""

    def __init__(self, api, ctrl, period_s):
        self.api, self.ctrl, self.period = api, ctrl, period_s
        self.lock = threading.Lock()
        self.resp = None
        self.resp_at = 0.0
        self.ok_once = False
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True, name="heartbeat")

    def start(self):
        self.thread.start()

    def _body(self):
        return {"controller_id": self.ctrl.controller_id, "ts": now_iso(), "state": self.ctrl.state,
                "current_job_id": self.ctrl.current_job_id, "devices": self.ctrl.devices.statuses()}

    def beat(self):
        resp = self.api.heartbeat(self._body())
        with self.lock:
            self.resp, self.resp_at = resp, time.monotonic()
        if not self.ok_once:
            log.info("서버 연결됨")
            self.ok_once = True
        return resp

    def _loop(self):
        fails = 0
        while not self.stop.is_set():
            t0 = time.monotonic()
            try:
                self.beat()
                fails = 0
            except ApiError as e:
                fails += 1
                if fails in (1, 5) or fails % 30 == 0:
                    log.warning("%s (연속 %d회)", e, fails)
            self.stop.wait(max(0.1, self.period - (time.monotonic() - t0)))

    def latest(self):
        with self.lock:
            return self.resp, self.resp_at

    def dock_ready(self, max_age_s):
        resp, at = self.latest()
        if resp is None or time.monotonic() - at > max_age_s:
            try:
                resp = self.beat()          # 오래됐으면 지금 새로 확인
            except ApiError as e:
                log.warning("적재 가능 확인 실패: %s", e)
                return None
        return bool(resp.get("robot_dock_ready"))

    def abort_requested(self, job_id):
        resp, _ = self.latest()
        return bool(resp) and resp.get("abort_job_id") == job_id


class LocalLink:
    """--once: 서버 없이. 적재 가능은 항상 true, 또는 --ask-dock이면 Enter를 받을 때까지 false."""

    def __init__(self, ask):
        self.ask = ask
        self.asked = False
        self.confirmed = threading.Event()
        if not ask:
            self.confirmed.set()

    def dock_ready(self, max_age_s):
        if not self.confirmed.is_set() and not self.asked:
            self.asked = True             # 한 번만 묻고, 입력은 스레드 하나가 기다림
            print("\n>>> 터틀봇(바구니)이 적재 위치에 있으면 이 터미널에서 Enter — Dobot이 집으러 감 <<<\n", flush=True)
            threading.Thread(target=lambda: (sys.stdin.readline(), self.confirmed.set()), daemon=True).start()
        return self.confirmed.is_set()

    def abort_requested(self, job_id):
        return False


# ---------------------------------------------------------------------- 제어기
class Controller:
    def __init__(self, cfg, devices):
        self.cfg = cfg
        self.devices = devices
        self.controller_id = cfg["controller_id"]
        self.state = "idle"
        self.current_job_id = None
        self.seen_jobs = set()
        self.stop_event = threading.Event()
        self.reset_event = threading.Event()
        self.last_error = None

    def set_state(self, s):
        if s != self.state:
            log.info("상태: %s → %s", self.state, s)
        self.state = s

    def connect_all(self):
        ok_all = True
        for name, dev in self.devices.all().items():
            res = dev.connect()
            kind = self.devices.kinds[name]
            if res.ok:
                log.info("[%s:%s] 연결 OK %s", name, kind, res.message)
            else:
                ok_all = False
                log.error("[%s:%s] 연결 실패: %s %s", name, kind, res.error_code, res.message)
        return ok_all

    def home_all(self):
        for name in ("soarm", "dobot"):
            res = getattr(self.devices, name).home()
            if not res.ok:
                log.error("[%s] 홈 실패: %s %s", name, res.error_code, res.message)
                return False
        return True

    def run_job(self, job, link, send):
        self.current_job_id = job["job_id"]
        self.seen_jobs.add(job["job_id"])
        self.set_state("running")

        def on_event(e):
            err = f"  error={e['error']}" if e["error"] else ""
            log.info("event #%d %s/%s %s item=%s unit=%s%s", e["event_seq"], e["step"], e["device"], e["status"],
                     e["item_index"], e["unit_index"], err)

        reporter = EventReporter(job["job_id"], send, on_event)
        runner = JobRunner(self.devices, link, reporter, self.cfg, self.set_state, self.stop_event)
        try:
            ok, reason = runner.run(job)
        except Exception as e:  # noqa: BLE001 — 보고 실패(409 등)·예상 못 한 오류 → 정지
            log.exception("job 실행 중 오류")
            self.devices.stop_all()
            ok, reason = False, f"{type(e).__name__}: {e}"
        self.current_job_id = None
        if ok:
            self.set_state("idle")
            log.info("job %s 완료", job["job_id"])
        else:
            self.last_error = reason
            self.set_state("error")
            log.error("job %s 실패(%s) — 실제 약 위치를 확인·정리한 뒤 'r' + Enter로 리셋", job["job_id"], reason)
        return ok


def console(ctrl):
    """터미널 명령: r 리셋, s 상태, q 종료."""
    for line in sys.stdin:
        cmd = line.strip().lower()
        if cmd == "r":
            if ctrl.state == "error":
                ctrl.reset_event.set()
            else:
                print(f"지금 상태는 {ctrl.state} — 리셋은 error일 때만")
        elif cmd == "s":
            print(f"state={ctrl.state} job={ctrl.current_job_id} last_error={ctrl.last_error} "
                  f"devices={ctrl.devices.statuses()}")
        elif cmd == "q":
            ctrl.stop_event.set()
            return


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=None, help="기본 config/devices.yaml")
    ap.add_argument("--adapter", choices=["mock", "real", "robodk"], help="모든 장비를 mock / real / robodk(시뮬레이션)로 덮어쓰기")
    ap.add_argument("--once", action="store_true", help="서버 없이 --job 하나만 실행하고 종료")
    ap.add_argument("--job", help="--once로 실행할 job JSON 파일 (sample_job.json)")
    ap.add_argument("--ask-dock", action="store_true", help="--once에서 Dobot 적재 직전에 Enter로 확인")
    ap.add_argument("--no-home", action="store_true", help="시작할 때 SO-ARM·Dobot 홈 이동 생략")
    ap.add_argument("--server", help="서버 주소 덮어쓰기 (예: http://127.0.0.1:8080 — tools/fake_server.py)")
    ap.add_argument("--token", help="서버 토큰 덮어쓰기")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname).1s %(name)s: %(message)s", datefmt="%H:%M:%S")
    cfg = load_config(args.config)
    if args.adapter:
        cfg["adapter"], cfg["adapters"] = args.adapter, {}
    devices = build(cfg)
    ctrl = Controller(cfg, devices)
    log.info("장비: %s", devices.kinds)

    def on_sigint(signum, frame):
        log.warning("Ctrl+C — 모든 장비 stop()")
        ctrl.stop_event.set()
        devices.stop_all()
    signal.signal(signal.SIGINT, on_sigint)

    try:
        if not ctrl.connect_all():
            ctrl.set_state("error")
        elif not args.no_home and not ctrl.home_all():
            ctrl.set_state("error")

        if args.once:
            if not args.job:
                ap.error("--once에는 --job 파일이 필요")
            if ctrl.state == "error":
                log.error("장비 준비 실패 — 실행하지 않음")
                return 2
            job_file = Path(args.job) if Path(args.job).is_file() else path(args.job)
            job = json.loads(job_file.read_text(encoding="utf-8"))
            ok = ctrl.run_job(job, LocalLink(args.ask_dock), send=lambda e: None)
            return 0 if ok else 1

        server = dict(cfg.get("server") or {})
        if args.server:
            server["url"] = args.server
        if args.token is not None:
            server["token"] = args.token
        api = ApiClient(server["url"], server.get("token", ""), float(server.get("timeout_s", 3)))
        link = ServerLink(api, ctrl, float(cfg["heartbeat_s"]))
        link.start()
        threading.Thread(target=console, args=(ctrl,), daemon=True).start()
        log.info("서버 %s 대기 중 (r=리셋, s=상태, q=종료)", server["url"])

        while not ctrl.stop_event.is_set():
            if ctrl.state == "error":
                if ctrl.reset_event.wait(0.5):
                    ctrl.reset_event.clear()
                    log.info("리셋: 장비 연결 확인 → 홈")
                    if ctrl.connect_all() and ctrl.home_all():
                        ctrl.set_state("idle")
                    else:
                        log.error("리셋 실패 — 장비를 확인하고 다시 r")
                continue
            resp, _ = link.latest()
            job = (resp or {}).get("job")
            if ctrl.state == "idle" and job and job.get("job_id") not in ctrl.seen_jobs:
                if (resp or {}).get("abort_job_id") == job["job_id"]:
                    ctrl.seen_jobs.add(job["job_id"])
                    continue
                log.info("job 수신: %s %s", job["job_id"], job.get("items"))
                ctrl.run_job(job, link, send=lambda e: api.post_event(e, ctrl.stop_event))
            ctrl.stop_event.wait(0.2)
        link.stop.set()
        return 0
    finally:
        devices.stop_all()
        devices.close_all()
        log.info("종료")


if __name__ == "__main__":
    sys.exit(main())
