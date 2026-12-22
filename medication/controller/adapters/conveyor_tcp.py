"""컨베이어 어댑터 (RP5 TCP 서버의 클라이언트).

run_to_end(timeout):
    start → 0.1초마다 ping(서버 watchdog keepalive) + 끝단 도착 확인 → 도착하면 stop.
    도착 확인: arrival_fn(D435i is_present)이 arrive_frames번 연속 True.
    arrival_fn이 없으면 time_based_run_s 동안 돌리고 정지.
    timeout 안에 도착이 안 보이면 stop → conveyor_timeout.
"""
from __future__ import annotations

import json
import logging
import socket
import threading
import time

from .base import ConveyorAdapter, fail, guarded, ok

log = logging.getLogger(__name__)


class Link:
    def __init__(self, host, port, timeout=2.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        self.f = self.sock.makefile("rwb")

    def cmd(self, c):
        self.f.write((json.dumps({"cmd": c}) + "\n").encode())
        self.f.flush()
        line = self.f.readline()
        if not line:
            raise ConnectionError("컨베이어 서버 연결 끊김")
        r = json.loads(line)
        if not r.get("ok"):
            raise RuntimeError(f"컨베이어 서버 오류: {r}")
        return r

    def close(self):
        try:
            self.f.close()
            self.sock.close()
        except OSError:
            pass


class TcpConveyor(ConveyorAdapter):
    def __init__(self, cfg, arrival_fn=None):
        self.host = cfg.get("host", "192.168.0.21")
        self.port = int(cfg.get("port", 9000))
        self.arrival_fn = arrival_fn
        self.arrive_frames = int(cfg.get("arrive_frames", 2))
        self.extra_run_s = float(cfg.get("extra_run_s", 0.0))
        self.time_based_run_s = float(cfg.get("time_based_run_s", 6.0))
        self.poll_s = 0.1
        self._stop = threading.Event()
        self._state = "unknown"

    def _send_stop(self):
        try:
            link = Link(self.host, self.port)
            try:
                link.cmd("stop")
            finally:
                link.close()
            return True
        except Exception as e:  # noqa: BLE001
            log.error("컨베이어 stop 전송 실패: %s (서버 watchdog이 %s초 안에 정지함)", e, 2)
            return False

    @guarded("conveyor_error")
    def connect(self):
        self._stop.clear()
        link = Link(self.host, self.port)
        try:
            r = link.cmd("status")
            if r.get("running"):
                link.cmd("stop")
        finally:
            link.close()
        self._state = "ok"
        return ok(f"{self.host}:{self.port}")

    def stop(self):
        self._stop.set()
        self._send_stop()

    @guarded("conveyor_error")
    def run_to_end(self, timeout_s):
        self._stop.clear()
        if self.arrival_fn is not None and self.arrival_fn() is True:
            return fail("conveyor_error", "돌리기 전에 이미 끝단에 무언가 있음 — 끝단을 비우고 리셋")
        link = Link(self.host, self.port)
        t0 = time.monotonic()
        try:
            link.cmd("start")
            hits = 0
            while True:
                t = time.monotonic() - t0
                if self._stop.is_set():
                    return fail("conveyor_error", "stop() 요청")
                if self.arrival_fn is None:
                    if t >= self.time_based_run_s:
                        break
                else:
                    seen = self.arrival_fn()
                    hits = hits + 1 if seen else 0
                    if hits >= self.arrive_frames:
                        break
                    if t > timeout_s:
                        return fail("conveyor_timeout", f"{timeout_s:.0f}초 안에 끝단 도착이 보이지 않음")
                r = link.cmd("ping")
                if not r.get("running"):
                    return fail("conveyor_error", "서버에서 컨베이어가 멈춤 (watchdog/최대 시간)")
                time.sleep(self.poll_s)
            if self.extra_run_s > 0:
                end = time.monotonic() + self.extra_run_s
                while time.monotonic() < end:
                    link.cmd("ping")
                    time.sleep(self.poll_s)
            link.cmd("stop")
            return ok("끝단 도착", seconds=round(time.monotonic() - t0, 2),
                      by="camera" if self.arrival_fn else "time")
        finally:
            try:
                link.cmd("stop")      # 어떤 경로로 나가든 정지
            except Exception:  # noqa: BLE001
                self._send_stop()
            link.close()
