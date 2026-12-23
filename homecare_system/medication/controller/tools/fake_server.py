"""서버 담당자를 기다리지 않고 제어기를 시험하는 가짜 서버 (API 2개만).

    python tools/fake_server.py --port 8080 --token test-token

터미널 명령 (Enter):
    job A1 MED_A 1            품목 하나짜리 job 발행 (슬롯, 약, 개수)
    job A1 MED_A 1 A2 MED_B 2 품목 여러 개
    jobfile sample_job.json   파일의 job 발행 (job_id는 새로 붙임)
    dock on | dock off        robot_dock_ready (기본 on)
    abort                     지금 job 중단 요청 (abort_job_id)
    s                         상태
    q                         종료

문서 규칙대로: 제어기가 첫 job-event를 보낼 때까지 같은 job을 계속 싣는다.
(job_id, event_seq)가 같고 내용도 같으면 200(중복 저장 안 함), 내용이 다르면 409.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class State:
    def __init__(self, token):
        self.token = token
        self.lock = threading.Lock()
        self.pending_job = None
        self.last_job_id = None
        self.dock_ready = True
        self.abort_job_id = None
        self.events = {}            # (job_id, seq) -> event
        self.job_status = {}        # job_id -> scheduled/preparing/prepared/failed
        self.last_hb = None
        self.n = 0

    def new_job(self, items):
        with self.lock:
            self.n += 1
            job_id = f"fake-job-{int(time.time())}-{self.n}"
            self.pending_job = {"job_id": job_id, "command": "prepare_medication",
                                "scheduled_at": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
                                "items": items, "destination": "robot_basket"}
            self.job_status[job_id] = "scheduled"
            self.last_job_id = job_id
            return job_id


ST: State


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):  # noqa: N802
        if ST.token and self.headers.get("Authorization") != f"Bearer {ST.token}":
            return self._send(401, {"error": "bad token"})
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if self.path == "/api/medication/heartbeat":
            with ST.lock:
                ST.last_hb = body
                resp = {"job": ST.pending_job, "robot_dock_ready": ST.dock_ready, "abort_job_id": ST.abort_job_id}
            return self._send(200, resp)
        if self.path == "/api/medication/job-events":
            key = (body.get("job_id"), body.get("event_seq"))
            with ST.lock:
                old = ST.events.get(key)
                if old is not None:
                    return self._send(200 if old == body else 409, {"duplicate": True})
                ST.events[key] = body
                jid = body.get("job_id")
                if ST.pending_job and ST.pending_job["job_id"] == jid:
                    ST.pending_job = None            # 첫 이벤트를 받으면 더는 싣지 않음
                if body.get("status") in ("failed", "aborted"):
                    ST.job_status[jid] = "failed"
                elif body.get("step") == "done" and body.get("status") == "completed":
                    ST.job_status[jid] = "prepared"
                else:
                    ST.job_status[jid] = "preparing"
            err = f" error={body['error']}" if body.get("error") else ""
            det = f" detail={body['detail']}" if body.get("detail") else ""
            print(f"[event] {body.get('job_id')} #{body.get('event_seq')} {body.get('step')}/{body.get('device')} "
                  f"{body.get('status')} item={body.get('item_index')} unit={body.get('unit_index')}{det}{err}"
                  f"  → job {ST.job_status.get(jid)}", flush=True)
            return self._send(200, {"ok": True})
        self._send(404, {"error": "unknown path"})


def parse_items(tokens):
    if len(tokens) % 3:
        raise ValueError("슬롯 약 개수 를 3개씩: job A1 MED_A 1")
    return [{"medication_id": tokens[k + 1], "quantity": int(tokens[k + 2]), "storage_slot": tokens[k]}
            for k in range(0, len(tokens), 3)]


def console():
    print(__doc__.split("터미널 명령")[1].split("문서 규칙")[0])
    for line in sys.stdin:
        t = line.split()
        if not t:
            continue
        try:
            if t[0] == "job":
                print("발행:", ST.new_job(parse_items(t[1:])))
            elif t[0] == "jobfile":
                items = json.loads(Path(t[1]).read_text(encoding="utf-8"))["items"]
                print("발행:", ST.new_job(items))
            elif t[0] == "dock":
                ST.dock_ready = t[1] == "on"
                print("robot_dock_ready =", ST.dock_ready)
            elif t[0] == "abort":
                hb = ST.last_hb or {}
                ST.abort_job_id = hb.get("current_job_id") or ST.last_job_id
                print("abort_job_id =", ST.abort_job_id)
            elif t[0] == "s":
                hb = ST.last_hb or {}
                print(f"제어기 state={hb.get('state')} job={hb.get('current_job_id')} devices={hb.get('devices')}")
                print(f"dock={ST.dock_ready} abort={ST.abort_job_id} jobs={ST.job_status}")
            elif t[0] == "q":
                import os
                os._exit(0)
            else:
                print("알 수 없는 명령")
        except Exception as e:  # noqa: BLE001
            print("오류:", e)


def main():
    global ST
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--token", default="test-token", help="빈 문자열이면 토큰 검사 안 함")
    ap.add_argument("--no-console", action="store_true")
    args = ap.parse_args()
    ST = State(args.token)
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"가짜 서버 http://{args.host}:{args.port}  token={args.token!r}", flush=True)
    if not args.no_console:
        threading.Thread(target=console, daemon=True).start()
    srv.serve_forever()


if __name__ == "__main__":
    main()
