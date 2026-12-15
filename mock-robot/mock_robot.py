#!/usr/bin/env python3
"""
Mock Robot — 터틀봇 대신 서버와 통신하는 가짜 로봇 (02 문서 3-2 API 명세 기준)

표준 라이브러리만 사용한다. Python 3.10+.

    python3 mock_robot.py                      # 정상 순찰 + 키보드 명령
    python3 mock_robot.py --auto path-b        # 시작 3초 뒤 경로 B 자동 발생
    python3 mock_robot.py --interval 2 --server http://192.168.0.10:8080

실행 중 키보드 명령 (Enter):
    b               경로 B: 순찰 중 쓰러진 사람 발견 → 응급 시작
    mmwave X Y      관제의 "mmWave 시뮬레이션" 버튼 대신 서버에 simulate_mmwave 명령 생성 (경로 A)
    release         관제의 "응급 해제" 버튼 대신 서버에 end_emergency 명령 생성
    pause N         heartbeat 를 N초 멈춤 (연결 확인 중 10초 / 응답 없음 30초 확인용)
    dup             마지막 이벤트를 똑같이 재전송 (기대: 200, 중복 저장 안 됨)
    conflict        마지막 이벤트의 message_id 로 다른 내용 전송 (기대: 409)
    early           등록 안 된 event_id 로 사진 업로드 (기대: 422 재시도 후 로컬 보관)
    status          현재 상태
    q               종료

로봇 쪽 규칙 (명세):
  - heartbeat 1~2초, 재전송 안 함. 응답에 명령이 오면 실행하고 다음 heartbeat 의 command_result 로 보고,
    서버가 ack_command_id 를 줄 때까지 매번 다시 보고
  - 같은 command_id 중복 실행 금지, expires_at 확인, 응급 중 다른 명령은 failed(busy_emergency)
  - 이벤트·사진은 순서대로 보내는 송신함(outbox)에 넣는다. timeout·422·429·5xx 는 backoff 재시도,
    400·401·403·409 는 재시도 없이 기록. 사진은 emergency_started ACK 뒤에만 나간다(송신함 순서로 보장),
    422 는 약 30초 재시도 후 로컬 보관
"""

import argparse
import json
import queue
import random
import secrets
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent

# 순찰 경로: (x, y, yaw, room)
WAYPOINTS = [
    (1.42, -0.35, 1.57, "living"),
    (3.00, -1.20, 0.00, "kitchen"),
    (2.10, 0.85, -0.40, "bedroom"),
    (0.50, 1.50, 3.14, "bathroom"),
]

RETRY_DROP = {400, 401, 403, 409}          # 재시도 없이 기록
CAPTURE_RETRY_SECONDS = 30                 # 422 사진 재시도 한도


def now_iso() -> str:
    """ISO 8601, offset 포함 (예: 2026-12-13T15:30:00.123+09:00)"""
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

    def post_json(self, path: str, body: dict, auth: bool = True):
        data = json.dumps(body).encode()
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["Authorization"] = f"Bearer {self.token}"
        return self._send(urllib.request.Request(self.base + path, data=data, headers=headers, method="POST"))

    def post_multipart(self, path: str, fields: dict, files: dict):
        boundary = "----mockrobot" + secrets.token_hex(8)
        parts = []
        for name, value in fields.items():
            parts.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'.encode()
                + value.encode() + b"\r\n")
        for name, (filename, content, ctype) in files.items():
            parts.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                f"Content-Type: {ctype}\r\n\r\n".encode() + content + b"\r\n")
        data = b"".join(parts) + f"--{boundary}--\r\n".encode()
        headers = {
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Authorization": f"Bearer {self.token}",
        }
        return self._send(urllib.request.Request(self.base + path, data=data, headers=headers, method="POST"))

    def _send(self, req):
        """(status, json|text) — 연결 실패는 (None, 오류 문자열)"""
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.status, _parse(r.read())
        except urllib.error.HTTPError as e:
            return e.code, _parse(e.read())
        except Exception as e:   # 연결 실패·응답 도중 끊김(IncompleteRead 등) 모두 일시 실패로 본다
            return None, f"{type(e).__name__}: {e}"


def _parse(raw: bytes):
    try:
        return json.loads(raw.decode() or "null")
    except ValueError:
        return raw.decode(errors="replace")


# ---------------------------------------------------------------------------
# Mock Robot
# ---------------------------------------------------------------------------
class MockRobot:
    def __init__(self, args):
        self.args = args
        self.http = Http(args.server, args.token)
        self.robot_id = args.robot_id
        self.map_id = args.map_id
        self.boot_id = secrets.token_hex(2)
        self.seq = 0

        self.lock = threading.RLock()
        self.running = True
        self.mode = "patrol"
        self.nav_state = "moving"
        self.battery = 0.95
        self.wp_index = 0
        self.pose = WAYPOINTS[0]

        self.event_id = None
        self.event_counter = 0
        self.msg_seq = 0
        self.capture_seq = 0
        self.last_event = None

        self.pending_result = None          # 서버 ack 전까지 매 heartbeat 에 실을 결과
        self.seen_commands = set()          # 같은 command_id 중복 실행 금지
        self.hb_paused_until = 0.0
        self.outbox = queue.Queue()

        self.images = [p.read_bytes() for p in sorted((HERE / "testdata").glob("*.jpg"))]
        if not self.images:
            raise SystemExit("mock-robot/testdata/*.jpg 가 없습니다.")

    # ----------------------------------------------------------- heartbeat
    def heartbeat_loop(self):
        failures = 0
        while self.running:
            if time.time() < self.hb_paused_until:
                time.sleep(0.2)
                continue
            try:
                body = self.build_heartbeat()
                status, resp = self.http.post_json("/api/robot/heartbeat", body)
                if status == 200 and isinstance(resp, dict):
                    if failures:
                        log("heartbeat", f"복구 — {failures}회 실패 뒤 다시 연결됨 (seq={body['seq']})")
                        failures = 0
                    self.handle_heartbeat_response(resp)
                else:
                    failures += 1
                    if failures <= 3 or failures % 10 == 0:   # 서버가 오래 꺼져 있어도 로그가 넘치지 않게
                        log("heartbeat", f"실패 {failures}회째 status={status} {resp}")
            except Exception as e:   # 어떤 오류가 나도 heartbeat 는 멈추지 않는다
                failures += 1
                log("heartbeat", f"예외 {type(e).__name__}: {e}")
            time.sleep(self.args.interval)

    def build_heartbeat(self) -> dict:
        with self.lock:
            self.seq += 1
            self.battery = max(0.05, self.battery - 0.0005)
            if self.mode == "patrol" and self.seq % 5 == 0:
                self.wp_index = (self.wp_index + 1) % len(WAYPOINTS)
                self.pose = WAYPOINTS[self.wp_index]
            x, y, yaw, room = self.pose
            body = {
                "robot_id": self.robot_id, "boot_id": self.boot_id, "seq": self.seq, "ts": now_iso(),
                "mode": self.mode, "event_id": self.event_id, "map_id": self.map_id,
                "pose": {"x": x, "y": y, "yaw": yaw}, "room": room,
                "nav_state": self.nav_state, "battery": round(self.battery, 3),
                "person": self.person_sample(room),
                "modules": {"camera": "ok", "navigation": "ok", "pose_detection": "ok",
                            "microphone": "unknown", "speaker": "unknown"},
                "command_result": self.pending_result,
            }
        return body

    def person_sample(self, room: str) -> dict:
        if self.mode == "emergency":
            return {"detected": True, "confidence": 0.9, "room": room, "posture": "lying",
                    "activity": "stationary", "observation_quality": "valid", "observed_at": now_iso()}
        r = random.random()
        if r < 0.15:   # 관찰 불가: detected null
            return {"detected": None, "confidence": None, "room": room, "posture": "unknown",
                    "activity": "unknown", "observation_quality": "occluded", "observed_at": now_iso()}
        if r < 0.45:   # 유효 관찰, 미발견: false
            return {"detected": False, "confidence": 0.8, "room": room, "posture": "unknown",
                    "activity": "unknown", "observation_quality": "valid", "observed_at": now_iso()}
        return {"detected": True, "confidence": round(random.uniform(0.75, 0.97), 2), "room": room,
                "posture": random.choice(["standing", "sitting", "sitting", "lying"]),
                "activity": random.choice(["moving", "stationary"]),
                "observation_quality": "valid", "observed_at": now_iso()}

    def handle_heartbeat_response(self, resp: dict):
        ack = resp.get("ack_command_id")
        with self.lock:
            if ack and self.pending_result and self.pending_result["command_id"] == ack:
                log("command", f"{ack} 결과 수신 확인(ack) → 재보고 중단")
                self.pending_result = None
        if resp.get("command") not in (None, "none"):
            self.execute_command(resp)

    # ------------------------------------------------------------ commands
    def execute_command(self, c: dict):
        cid, name = c.get("command_id"), c.get("command")
        with self.lock:
            if cid in self.seen_commands:
                return   # 같은 명령이 결과 전까지 반복해서 옴 → 다시 실행하지 않음
            self.seen_commands.add(cid)
        log("command", f"수신 {cid} {name} event_id={c.get('event_id')} parameters={c.get('parameters')}")

        expires = c.get("expires_at")
        if expires and datetime.fromisoformat(expires.replace("Z", "+00:00")) < datetime.now(timezone.utc):
            return self.set_result(cid, "failed", "expired")

        if name == "simulate_mmwave":
            if self.mode == "emergency":
                return self.set_result(cid, "failed", "busy_emergency")
            p = c.get("parameters") or {}
            threading.Thread(target=self.scenario_path_a, args=(p.get("x"), p.get("y")), daemon=True).start()
            return self.set_result(cid, "completed", None)

        if name == "end_emergency":
            with self.lock:
                if self.event_id is None or c.get("event_id") != self.event_id:
                    return self.set_result(cid, "failed", "event_mismatch")
                self.emit("emergency_ended")
                log("mode", f"응급 종료 {self.event_id} → patrol")
                self.mode, self.event_id, self.nav_state = "patrol", None, "moving"
            return self.set_result(cid, "completed", None)

        if name == "medication_reminder":
            if self.mode == "emergency":
                return self.set_result(cid, "failed", "busy_emergency")
            p = c.get("parameters") or {}
            log("reminder", f"🔔 복약 알림 안내: {p.get('medication_name') or p.get('medication_id')} 이(가) "
                            f"{p.get('destination')} 에 준비되었습니다 (실제 로봇은 스피커·화면으로 안내)")
            return self.set_result(cid, "completed", None)

        return self.set_result(cid, "failed", "unsupported_command")

    def set_result(self, cid, status, error):
        with self.lock:
            self.pending_result = {"command_id": cid, "status": status, "error": error}
        log("command", f"결과 {cid} {status}{' (' + error + ')' if error else ''} → 다음 heartbeat 부터 보고")

    # -------------------------------------------------------------- events
    def start_emergency(self, **fields) -> bool:
        with self.lock:
            if self.mode == "emergency":
                log("scenario", f"이미 응급 중({self.event_id}) — 무시")
                return False
            self.event_counter += 1
            self.event_id = f"evt-{datetime.now():%Y%m%d}-{self.boot_id}{self.event_counter:02d}"
            self.msg_seq = 0
            self.capture_seq = 0
            self.mode = "emergency"
            log("mode", f"응급 시작 {self.event_id} ({fields.get('source')})")
            self.emit("emergency_started", **fields)
            return True

    def emit(self, type_: str, **fields):
        """이벤트를 만들어 송신함에 넣는다. message_id = {event_id}-{nn}"""
        with self.lock:
            self.msg_seq += 1
            x, y, yaw, room = self.pose
            body = {
                "event_id": self.event_id, "message_id": f"{self.event_id}-{self.msg_seq:02d}",
                "robot_id": self.robot_id, "ts": now_iso(), "type": type_, "mode": self.mode,
                "map_id": self.map_id, "pose": {"x": x, "y": y, "yaw": yaw}, "room": room,
            }
            body.update(fields)
            self.last_event = body
        self.outbox.put(("event", body))

    def capture(self, event_id=None):
        with self.lock:
            self.capture_seq += 1
            x, y, yaw, room = self.pose
            meta = {
                "event_id": event_id or self.event_id, "capture_id": str(uuid.uuid4()),
                "robot_id": self.robot_id, "ts": now_iso(), "seq": self.capture_seq, "total": None,
                "pose": {"x": x, "y": y, "yaw": yaw}, "room": room,
                "detection": {"detected": True, "confidence": 0.87, "bbox": [212, 140, 498, 360]},
            }
            image = self.images[(self.capture_seq - 1) % len(self.images)]
        self.outbox.put(("capture", (meta, image)))

    def outbox_loop(self):
        """송신함을 순서대로 보낸다. 앞 항목이 성공하기 전에는 다음 항목을 보내지 않는다."""
        while self.running:
            try:
                kind, item = self.outbox.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self.send_outbox_item(kind, item)
            except Exception as e:   # 송신 스레드도 멈추지 않게
                log(kind, f"예외 {type(e).__name__}: {e} — 이 항목은 건너뜀")

    def send_outbox_item(self, kind, item):
        """한 항목을 성공(200)·포기(400/401/403/409, 사진 30초)할 때까지 보낸다. 실패는 backoff 재시도."""
        started, attempt = time.time(), 0
        while self.running:
            if kind == "event":
                status, resp = self.http.post_json("/api/robot/events", item)
                label = f"{item['type']} {item['message_id']}"
            else:
                meta, image = item
                status, resp = self.http.post_multipart(
                    "/api/robot/captures", {"meta": json.dumps(meta)},
                    {"image": (f"{meta['capture_id']}.jpg", image, "image/jpeg")})
                label = f"capture seq={meta['seq']} event={meta['event_id']}"

            if status == 200:
                log(kind, f"OK  {label}")
                break
            if status in RETRY_DROP:
                log(kind, f"실패 {status} {label} — 재시도 안 함: {resp}")
                break
            if kind == "capture" and time.time() - started > CAPTURE_RETRY_SECONDS:
                log(kind, f"포기 {label} — {CAPTURE_RETRY_SECONDS}초 재시도 후 로컬 보관")
                break
            attempt += 1
            delay = min(0.5 * 2 ** attempt, 5.0)
            log(kind, f"재시도 {status} {label} — {delay:.1f}초 뒤 ({resp})")
            time.sleep(delay)

    # ----------------------------------------------------------- scenarios
    def scenario_path_b(self):
        """경로 B: 순찰 중 구역 밖에서 누운 사람 발견 → 10초 관찰(생략) → 응급"""
        evidence = {"posture": "lying", "surface": "floor", "activity": "stationary", "voice_response": "unknown"}
        with self.lock:
            self.pose = WAYPOINTS[2]          # bedroom
            self.nav_state = "idle"
        if not self.start_emergency(source="robot_camera", severity="emergency", abnormal_type="fall_suspected",
                                    target=None, evidence=evidence,
                                    detail={"stream_id": f"{self.robot_id}-live"}):
            return
        time.sleep(2)
        with self.lock:
            self.nav_state = "arrived"
        self.emit("arrived")
        time.sleep(1)
        self.emit("person_found", evidence=evidence)
        self.capture()
        time.sleep(2)
        self.capture()
        self.emit("capture_done", detail={"count": 2, "failed": 0})

    def scenario_path_a(self, x, y):
        """경로 A: mmWave 좌표(데모는 simulation) → 0.7m 접근점으로 이동 → 확인"""
        x = 2.40 if x is None else x
        y = 1.05 if y is None else y
        if not self.start_emergency(source="simulation", severity="suspected", abnormal_type="fall_suspected",
                                    target={"x": x, "y": y}, evidence=None, detail=None):
            return
        with self.lock:
            self.nav_state = "moving"
        time.sleep(3)
        with self.lock:
            self.pose = (x - 0.7, y, 0.0, "bedroom")
            self.nav_state = "arrived"
        self.emit("arrived")
        time.sleep(1)
        evidence = {"posture": "lying", "surface": "floor", "activity": "stationary", "voice_response": "none"}
        self.emit("person_found", evidence=evidence)
        self.emit("assessment_updated", severity="emergency", abnormal_type="unresponsive", evidence=evidence)
        self.capture()
        self.emit("capture_done", detail={"count": 1, "failed": 0})

    # ------------------------------------------------- operator shortcuts
    def web_command(self, body: dict):
        status, resp = self.http.post_json(f"/api/web/robots/{self.robot_id}/commands", body, auth=False)
        log("web", f"{status} {resp}")

    def handle_input(self, line: str):
        parts = line.split()
        if not parts:
            return
        cmd = parts[0].lower()
        if cmd == "b":
            threading.Thread(target=self.scenario_path_b, daemon=True).start()
        elif cmd == "mmwave":
            x = float(parts[1]) if len(parts) > 1 else 2.40
            y = float(parts[2]) if len(parts) > 2 else 1.05
            self.web_command({"command": "simulate_mmwave", "parameters": {"x": x, "y": y}})
        elif cmd == "release":
            if not self.event_id:
                log("web", "응급 중이 아닙니다")
            else:
                self.web_command({"command": "end_emergency", "event_id": self.event_id})
        elif cmd == "pause":
            sec = float(parts[1]) if len(parts) > 1 else 35
            self.hb_paused_until = time.time() + sec
            log("heartbeat", f"{sec:.0f}초 동안 멈춤")
        elif cmd == "dup":
            if self.last_event:
                self.outbox.put(("event", dict(self.last_event)))
                log("test", f"재전송 {self.last_event['message_id']} (기대: 200)")
        elif cmd == "conflict":
            if self.last_event:
                changed = dict(self.last_event, ts=now_iso())
                self.outbox.put(("event", changed))
                log("test", f"같은 message_id 다른 내용 {changed['message_id']} (기대: 409)")
        elif cmd == "early":
            self.capture(event_id=f"evt-unknown-{secrets.token_hex(2)}")
            log("test", "모르는 event_id 사진 (기대: 422 재시도 → 30초 뒤 로컬 보관)")
        elif cmd == "status":
            with self.lock:
                log("status", f"mode={self.mode} event={self.event_id} boot={self.boot_id} seq={self.seq} "
                              f"room={self.pose[3]} pending_result={self.pending_result} outbox={self.outbox.qsize()}")
        elif cmd in ("q", "quit", "exit"):
            self.running = False
        else:
            print(__doc__.split("로봇 쪽 규칙")[0].split("실행 중 키보드 명령")[1])

    # ----------------------------------------------------------------- run
    def run(self):
        log("start", f"robot={self.robot_id} boot={self.boot_id} server={self.args.server} "
                     f"interval={self.args.interval}s — 'help' 로 명령 보기")
        threading.Thread(target=self.heartbeat_loop, daemon=True).start()
        threading.Thread(target=self.outbox_loop, daemon=True).start()
        if self.args.auto:
            target = self.scenario_path_b if self.args.auto == "path-b" else (lambda: self.handle_input("mmwave"))
            threading.Timer(3.0, target).start()
        try:
            while self.running:
                self.handle_input(input())
        except KeyboardInterrupt:
            pass                                    # Ctrl+C = 종료
        except EOFError:
            try:                                    # 입력이 없는 환경(백그라운드)에서는 계속 돈다
                while self.running:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass
        self.running = False
        log("stop", "종료")


def main():
    p = argparse.ArgumentParser(description="Mock Robot (02 문서 API 기준)")
    p.add_argument("--server", default="http://localhost:8080")
    p.add_argument("--token", default="dev-tb3-01-token")
    p.add_argument("--robot-id", default="tb3-01")
    p.add_argument("--map-id", default="home-01")
    p.add_argument("--interval", type=float, default=1.0, help="heartbeat 주기(초), 명세 1~2초")
    p.add_argument("--auto", choices=["path-a", "path-b"], help="시작 3초 뒤 시나리오 자동 실행")
    MockRobot(p.parse_args()).run()


if __name__ == "__main__":
    main()
