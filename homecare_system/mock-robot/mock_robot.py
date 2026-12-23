#!/usr/bin/env python3
"""
Mock Robot — 터틀봇 대신 서버와 통신하는 가짜 로봇.
02 문서 3-2 API + 12/15 터틀봇 인계(HOME 대기 운영, 활동 미감지 출동, 복약 배달, 영상은 바닥 확인 뒤) 기준.

표준 라이브러리만 사용한다. Python 3.10+.

    python3 mock_robot.py                      # HOME 대기 + 키보드 명령
    python3 mock_robot.py --speed 2            # 이동·대기 시간 2배 빠르게
    python3 mock_robot.py --server http://192.168.0.10:8080

로봇이 받는 명령(관제 버튼 → heartbeat 응답):
    check_resident     활동 미감지 출동: 좌표 없이 거실 → 침실 순서로 둘러봄 (결과는 `found` 로 고름)
    simulate_mmwave    mmWave 좌표 출동: 좌표로 가서 확인. 지도 밖 좌표는 failed(target_out_of_map)
    end_emergency      응급 종료 → HOME 복귀
    medication_reminder 복약 배달: HOME 에서 약을 싣고 할머니 자리로 → 안내 → 15초 대기 → HOME

키보드 명령 (Enter):
    found floor|bed|none   다음 활동 미감지 출동의 결과 (기본 floor: 바닥에서 발견 → 응급)
    nobody                 다음 복약 배달에서 할머니 자리에 사람 없음 (person_not_seen)
    b                      순찰 중 카메라 발견(내부 시험용 경로): 응급 시작
    cr / mm / release      관제 버튼 대신 서버에 check_resident / simulate_mmwave(-0.5, 0.5) / end_emergency 생성
    pause N                heartbeat N초 중단 (10초 연결 확인 중 / 30초 응답 없음)
    dup / conflict / early 중복 재전송(200) / 같은 id 다른 내용(409) / 모르는 event_id 사진(422)
    status / q             상태 / 종료
"""

import argparse
import json
import queue
import secrets
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent

# 데모 무대 (12/22 실물 지도 real-home) — map 좌표 m. 관제 web/src/floorplan.js 와 같은 값
ROOMS = {"bedroom": (-2.35, -1.2, -1.465, 0.2), "living": (-1.465, -1.2, 0.23, 0.2)}   # x1, y1, x2, y2
HOME_POSE = (0.185, -0.17, 0.0, "living")            # 오른쪽 벽을 보고 섬 (로봇 명세 docked 예시)
MED_SPOT_POSE = (-0.60, -0.60, 3.14, "living")       # 할머니 자리 앞 (임시 — rooms 파일 med_spot 받으면 교체)
LOOK_POSES = [(-0.60, -0.50, 3.14, "living"), (-1.90, -0.50, 3.14, "bedroom")]
FLOOR_PERSON = (-1.90, -0.95)                        # 침실 바닥의 사람 (임시)
MMWAVE_DEFAULT = (-1.90, -0.95)   # 관제 버튼 좌표가 정해지면 같게

RETRY_DROP = {400, 401, 403, 409}
CAPTURE_RETRY_SECONDS = 30


def now_iso() -> str:
    """ISO 8601, offset 포함 (예: 2026-12-15T15:30:00.123+09:00)"""
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def log(tag: str, msg: str) -> None:
    print(f"{datetime.now():%H:%M:%S} [{tag:<9}] {msg}", flush=True)


def room_of(x, y):
    for name, (x1, y1, x2, y2) in ROOMS.items():
        if x1 <= x <= x2 and y1 <= y <= y2:
            return name
    return None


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
        except Exception as e:   # 연결 실패·응답 도중 끊김 모두 일시 실패로 본다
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
        self.mode = "idle"
        self.docked = True
        self.nav_state = "idle"
        self.battery = 0.95
        self.pose = HOME_POSE
        self.busy = False                 # 출동·배달 중 (HOME 을 떠나 있음)
        self.person_seen = False          # 이번 출동에서 사람을 찾았는지 (heartbeat person 에 반영)

        self.event_id = None
        self.event_counter = 0
        self.msg_seq = 0
        self.capture_seq = 0
        self.severity = None
        self.last_event = None

        self.medication = None            # {"command_id", "state"} — 다음 배달까지 계속 실음
        self.pending_result = None        # 서버 ack 전까지 매 heartbeat 에 실을 결과
        self.seen_commands = set()
        self.hb_paused_until = 0.0
        self.outbox = queue.Queue()

        self.found_variant = "floor"      # 다음 활동 미감지 출동 결과: floor | bed | none
        self.nobody_next = False          # 다음 복약 배달에서 사람 없음

        self.images = [p.read_bytes() for p in sorted((HERE / "testdata").glob("*.jpg"))]
        if not self.images:
            raise SystemExit("mock-robot/testdata/*.jpg 가 없습니다.")

    def wait(self, seconds):
        time.sleep(seconds / self.args.speed)

    def move_to(self, pose, seconds=2.0):
        with self.lock:
            self.docked = False
            self.nav_state = "moving"
        self.wait(seconds)
        with self.lock:
            self.pose = pose
            self.nav_state = "arrived"

    def go_home(self):
        self.move_to(HOME_POSE, 3.0)
        with self.lock:
            self.docked = True
            self.nav_state = "idle"
            self.busy = False
        log("mode", "HOME 도착 (docked=true)")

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
                    if failures <= 3 or failures % 10 == 0:
                        log("heartbeat", f"실패 {failures}회째 status={status} {resp}")
            except Exception as e:
                failures += 1
                log("heartbeat", f"예외 {type(e).__name__}: {e}")
            time.sleep(self.args.interval)

    def build_heartbeat(self) -> dict:
        with self.lock:
            self.seq += 1
            self.battery = max(0.05, self.battery - 0.0005)
            x, y, yaw, room = self.pose
            return {
                "robot_id": self.robot_id, "boot_id": self.boot_id, "seq": self.seq, "ts": now_iso(),
                "mode": self.mode, "event_id": self.event_id, "map_id": self.map_id,
                "pose": {"x": x, "y": y, "yaw": yaw}, "room": room,
                "nav_state": self.nav_state, "battery": round(self.battery, 3),
                "docked": self.docked, "medication": self.medication,
                "person": self.person_sample(room),
                "modules": {"camera": "ok", "navigation": "ok", "pose_detection": "ok",
                            "microphone": "unknown", "speaker": "unknown"},
                "command_result": self.pending_result,
            }

    def person_sample(self, room):
        if self.docked:   # HOME 에서는 벽을 보므로 방 관찰이 아님
            return {"detected": None, "confidence": None, "room": room, "posture": "unknown",
                    "activity": "unknown", "observation_quality": "unavailable", "observed_at": now_iso()}
        if self.mode == "emergency" and self.person_seen:
            return {"detected": True, "confidence": 0.9, "room": room, "posture": "lying",
                    "activity": "stationary", "observation_quality": "valid", "observed_at": now_iso()}
        return {"detected": False, "confidence": 0.8, "room": room, "posture": "unknown",
                "activity": "unknown", "observation_quality": "valid", "observed_at": now_iso()}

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
                return   # 결과가 갈 때까지 같은 명령이 반복해서 옴 → 다시 실행하지 않음
            self.seen_commands.add(cid)
        log("command", f"수신 {cid} {name} event_id={c.get('event_id')} parameters={c.get('parameters')}")

        expires = c.get("expires_at")
        if expires and datetime.fromisoformat(expires.replace("Z", "+00:00")) < datetime.now(timezone.utc):
            return self.set_result(cid, "failed", "expired")

        if name in ("simulate_mmwave", "check_resident", "medication_reminder") and self.mode == "emergency":
            return self.set_result(cid, "failed", "busy_emergency")

        if name == "check_resident":
            if self.busy:
                return self.set_result(cid, "failed", "busy_emergency")
            threading.Thread(target=self.scenario_check_resident, daemon=True).start()
            return self.set_result(cid, "completed", None)

        if name == "simulate_mmwave":
            p = c.get("parameters") or {}
            if not isinstance(p.get("x"), (int, float)) or not isinstance(p.get("y"), (int, float)):
                return self.set_result(cid, "failed", "invalid_parameters")
            if room_of(p["x"], p["y"]) is None:
                return self.set_result(cid, "failed", "target_out_of_map")
            threading.Thread(target=self.scenario_mmwave, args=(p["x"], p["y"]), daemon=True).start()
            return self.set_result(cid, "completed", None)

        if name == "end_emergency":
            with self.lock:
                if self.event_id is None:
                    return self.set_result(cid, "failed", "not_in_emergency")
                if c.get("event_id") != self.event_id:
                    return self.set_result(cid, "failed", "event_mismatch")
                self.emit("emergency_ended", severity=self.severity)
                log("mode", f"응급 종료 {self.event_id} → HOME 복귀")
                self.mode, self.event_id = "idle", None
                self.person_seen = False
            threading.Thread(target=self.go_home, daemon=True).start()
            return self.set_result(cid, "completed", None)

        if name == "medication_reminder":
            if not self.docked:
                return self.set_result(cid, "failed", "not_docked")
            threading.Thread(target=self.scenario_delivery, args=(cid, c.get("parameters") or {}), daemon=True).start()
            return self.set_result(cid, "completed", None)   # 접수 즉시 completed(출발함)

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
            self.busy = True
            self.person_seen = False
            self.severity = fields.get("severity")
            log("mode", f"응급 시작 {self.event_id} ({fields.get('source')}, {self.severity})")
            self.emit("emergency_started", **fields)
            return True

    def emit(self, type_: str, **fields):
        """이벤트를 만들어 송신함에 넣는다. message_id = {event_id}-{nn}"""
        with self.lock:
            if type_ == "person_found":
                self.person_seen = True
            if type_ == "assessment_updated" and fields.get("severity"):
                self.severity = fields["severity"]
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
            except Exception as e:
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
                return
            if status in RETRY_DROP:
                log(kind, f"실패 {status} {label} — 재시도 안 함: {resp}")
                return
            if kind == "capture" and time.time() - started > CAPTURE_RETRY_SECONDS:
                log(kind, f"포기 {label} — {CAPTURE_RETRY_SECONDS}초 재시도 후 로컬 보관")
                return
            attempt += 1
            delay = min(0.5 * 2 ** attempt, 5.0)
            log(kind, f"재시도 {status} {label} — {delay:.1f}초 뒤 ({resp})")
            time.sleep(delay)

    # ----------------------------------------------------------- scenarios
    FLOOR_EVIDENCE = {"posture": "lying", "surface": "floor", "activity": "stationary", "voice_response": "none"}

    def scenario_check_resident(self):
        """활동 미감지 출동: 좌표 없이 방을 차례로 둘러본다. 영상은 바닥의 사람을 확인한 뒤에만."""
        variant, self.found_variant = self.found_variant, "floor"   # 한 번 쓰면 기본(바닥 발견)으로 돌아감
        if not self.start_emergency(source="activity_alarm", severity="suspected", abnormal_type="unresponsive",
                                    target=None, evidence=None, detail=None):
            return
        checked = []
        for pose in LOOK_POSES:
            self.move_to(pose, 2.0)
            checked.append(pose[3])
            log("scenario", f"{pose[3]} 둘러보는 중")
            self.wait(1.0)
            if pose[3] == "bedroom" and variant == "floor":
                self.emit("person_found", evidence=self.FLOOR_EVIDENCE, target={"x": FLOOR_PERSON[0], "y": FLOOR_PERSON[1]},
                          detail={"stream_id": self.event_id})
                self.emit("assessment_updated", severity="emergency", abnormal_type="unresponsive",
                          evidence=self.FLOOR_EVIDENCE, detail=None)
                self.capture()
                self.wait(1.0)
                self.capture()
                self.emit("capture_done", detail={"total": 2, "reason": None})
                return
            if pose[3] == "bedroom" and variant == "bed":
                ev = {"posture": "lying", "surface": "furniture", "activity": "stationary", "voice_response": "unknown"}
                self.emit("person_found", evidence=ev, detail=None)      # 침대 위: 영상 없음, 사진 1장
                self.capture()
                self.emit("capture_done", detail={"total": 1, "reason": None})
                return
        self.emit("person_not_found", detail={"checked_rooms": checked})
        self.emit("capture_done", detail={"total": 0, "reason": "person_not_found"})

    def scenario_mmwave(self, x, y):
        """mmWave 좌표 출동: 좌표 0.7m 앞으로 가서 확인. 도착하면 영상 시작."""
        if not self.start_emergency(source="simulation", severity="suspected", abnormal_type="fall_suspected",
                                    target={"x": x, "y": y}, evidence=None, detail=None):
            return
        ax, yaw = (x - 0.7, 0.0) if room_of(x - 0.7, y) else (x + 0.7, 3.14)   # 지도 안쪽 접근점
        self.move_to((ax, y, yaw, room_of(ax, y) or room_of(x, y)), 3.0)
        self.emit("arrived", detail={"stream_id": self.event_id})
        self.wait(1.0)
        self.emit("person_found", evidence=self.FLOOR_EVIDENCE, detail=None)
        self.emit("assessment_updated", severity="emergency", abnormal_type="unresponsive",
                  evidence=self.FLOOR_EVIDENCE, detail=None)
        self.capture()
        self.emit("capture_done", detail={"total": 1, "reason": None})

    def scenario_path_b(self):
        """순찰 중 카메라 발견 (녹화 데모에서는 빠졌고 내부 시험용)"""
        with self.lock:
            self.pose = LOOK_POSES[1]
            self.docked = False
        if not self.start_emergency(source="robot_camera", severity="emergency", abnormal_type="fall_suspected",
                                    target={"x": FLOOR_PERSON[0], "y": FLOOR_PERSON[1]},
                                    evidence=self.FLOOR_EVIDENCE, detail=None):
            return
        self.wait(1.0)
        self.emit("person_found", evidence=self.FLOOR_EVIDENCE, detail={"stream_id": self.event_id})
        self.capture()
        self.emit("capture_done", detail={"total": 1, "reason": None})

    def scenario_delivery(self, cid, params):
        """복약 배달: 트레이에 실린 약을 할머니 자리로 → 음성 안내 → 15초 대기 → HOME"""
        nobody, self.nobody_next = self.nobody_next, False
        with self.lock:
            self.busy = True
            self.medication = {"command_id": cid, "state": "delivering"}
        log("delivery", f"출발 {params.get('medication_name') or params.get('medication_id')} → 할머니 자리")
        self.move_to(MED_SPOT_POSE, 3.0)
        if self.mode == "emergency":
            with self.lock:
                self.medication = {"command_id": cid, "state": "aborted"}
            return
        if nobody:
            log("delivery", "360° 둘러봐도 사람 없음 → 안내 못 하고 복귀 (응급 아님)")
            self.wait(2.0)
            with self.lock:
                self.medication = {"command_id": cid, "state": "person_not_seen"}
        else:
            log("delivery", "🔔 \"약 드실 시간입니다\" 음성 안내")
            with self.lock:
                self.medication = {"command_id": cid, "state": "delivered"}
            self.wait(15.0)
        self.go_home()

    # ------------------------------------------------- operator shortcuts
    def web_command(self, body: dict):
        status, resp = self.http.post_json(f"/api/web/robots/{self.robot_id}/commands", body, auth=False)
        log("web", f"{status} {resp}")

    def handle_input(self, line: str):
        parts = line.split()
        if not parts:
            return
        cmd = parts[0].lower()
        if cmd == "found" and len(parts) > 1 and parts[1] in ("floor", "bed", "none"):
            self.found_variant = parts[1]
            log("test", f"다음 활동 미감지 출동 1회 결과: {parts[1]} (그 뒤는 floor)")
        elif cmd == "nobody":
            self.nobody_next = True
            log("test", "다음 복약 배달: 할머니 자리에 사람 없음")
        elif cmd == "b":
            threading.Thread(target=self.scenario_path_b, daemon=True).start()
        elif cmd == "cr":
            self.web_command({"command": "check_resident"})
        elif cmd == "mm":
            x = float(parts[1]) if len(parts) > 1 else MMWAVE_DEFAULT[0]
            y = float(parts[2]) if len(parts) > 2 else MMWAVE_DEFAULT[1]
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
                log("status", f"mode={self.mode} docked={self.docked} event={self.event_id} boot={self.boot_id} "
                              f"seq={self.seq} room={self.pose[3]} medication={self.medication} "
                              f"pending_result={self.pending_result} outbox={self.outbox.qsize()}")
        elif cmd in ("q", "quit", "exit"):
            self.running = False
        else:
            print(__doc__.split("키보드 명령")[1])

    # ----------------------------------------------------------------- run
    def run(self):
        log("start", f"robot={self.robot_id} boot={self.boot_id} server={self.args.server} "
                     f"HOME 대기(docked=true) — 'help' 로 명령 보기")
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
        log("stop", "종료")


def main():
    p = argparse.ArgumentParser(description="Mock Robot (02 문서 + 12/15 인계)")
    p.add_argument("--server", default="http://localhost:8080")
    p.add_argument("--token", default="dev-tb3-01-token")
    p.add_argument("--robot-id", default="tb3-01")
    p.add_argument("--map-id", default="home-01")
    p.add_argument("--interval", type=float, default=1.0, help="heartbeat 주기(초), 명세 1~2초")
    p.add_argument("--speed", type=float, default=1.0, help="이동·대기 시간 배율")
    MockRobot(p.parse_args()).run()


if __name__ == "__main__":
    main()
