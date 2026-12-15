"""컨베이어 — RP5 에서 도는 conveyor_server.py 에 TCP 로 명령한다.

프로토콜: 한 줄 JSON 요청 → 한 줄 JSON 응답
  {"cmd": "run", "seconds": 3.0, "speed": 0.6}  → 다 돌고 멈춘 뒤 {"ok": true, "state": "stopped"}
  {"cmd": "start", "speed": 0.6}                → {"ok": true, "state": "running"}
  {"cmd": "stop"}                               → {"ok": true, "state": "stopped"}
  {"cmd": "status"}                             → {"ok": true, "state": "stopped" | "running"}
도착 센서가 없으므로 run_seconds(21일 측정)만큼 돌린 뒤 카메라로 확인한다.
"""
import json
import socket
import time

from . import StepFailed, require


class MockConveyor:
    name = "mock"

    def __init__(self, cfg, speed=1.0, log=print):
        self.speed = speed
        self.log = log

    def health(self):
        return "ok"

    def transport(self):
        self.log("conveyor", "[mock] 이송 중")
        time.sleep(3.0 / self.speed)
        self.log("conveyor", "[mock] 정지")

    def stop(self):
        pass

    def close(self):
        pass


class TcpConveyor:
    name = "real"

    def __init__(self, cfg, speed=1.0, log=print):
        self.log = log
        self.host = require(cfg.get("host"), "conveyor.host")
        self.port = int(cfg.get("port", 5050))
        self.run_seconds = float(require(cfg.get("run_seconds"), "conveyor.run_seconds"))
        self.motor_speed = float(cfg.get("speed", 0.6))
        st = self._call({"cmd": "status"}, timeout=3)
        self.log("conveyor", f"연결 {self.host}:{self.port} state={st.get('state')}")

    def _call(self, req, timeout):
        with socket.create_connection((self.host, self.port), timeout=timeout) as s:
            s.settimeout(timeout)
            s.sendall((json.dumps(req) + "\n").encode())
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = s.recv(4096)
                if not chunk:
                    break
                buf += chunk
        resp = json.loads(buf.decode() or "{}")
        if not resp.get("ok"):
            raise RuntimeError(resp.get("error", "conveyor error"))
        return resp

    def health(self):
        try:
            self._call({"cmd": "status"}, timeout=2)
            return "ok"
        except Exception:
            return "disconnected"

    def transport(self):
        self.log("conveyor", f"run {self.run_seconds}s speed={self.motor_speed}")
        try:
            self._call({"cmd": "run", "seconds": self.run_seconds, "speed": self.motor_speed},
                       timeout=self.run_seconds + 5)
        except Exception as e:
            self.stop()
            self.log("conveyor", f"오류 {e}")
            raise StepFailed("conveyor_error") from e

    def stop(self):
        try:
            self._call({"cmd": "stop"}, timeout=2)
        except Exception as e:
            self.log("conveyor", f"정지 명령 실패 {e} — RP5 를 직접 확인하세요")

    def close(self):
        self.stop()


def create(kind, cfg, speed, log):
    return TcpConveyor(cfg, speed, log) if kind == "real" else MockConveyor(cfg, speed, log)
