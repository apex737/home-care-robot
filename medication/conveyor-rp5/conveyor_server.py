# -*- coding: utf-8 -*-
"""컨베이어 TCP 서버 — 라즈베리파이 5에서 실행. 모터 구동은 기존 conveyer_fixed.py와 같다
(gpiod, DIR=17, STEP=27, ENABLE=22, 스텝 펄스 0.1ms/0.1ms, ENABLE은 0이 켜짐).

    python3 conveyor_server.py                 # 0.0.0.0:9000
    python3 conveyor_server.py --dry-run       # GPIO 없이 (노트북에서 시험)

프로토콜: 한 줄에 JSON 하나 (UTF-8, '\n'으로 끝)
    → {"cmd": "start"}   ← {"ok": true, "running": true}
    → {"cmd": "stop"}    ← {"ok": true, "running": false}
    → {"cmd": "status"}  ← {"ok": true, "running": false, "run_s": 0.0}
    → {"cmd": "ping"}    ← {"ok": true, "running": true}   (돌리는 동안 keepalive)

안전:
  - 돌고 있을 때 WATCHDOG_S 동안 어느 클라이언트에서도 메시지가 없으면 스스로 정지 (제어기가 죽거나 와이파이가 끊겨도 멈춤)
  - start를 보낸 연결이 끊기면 정지
  - 한 번에 MAX_RUN_S 넘게 돌지 않음
  - Ctrl+C / 종료 시 정지 후 GPIO 해제
"""
import argparse
import json
import socketserver
import threading
import time

DIR_PIN = 17
STEP_PIN = 27
ENABLE_PIN = 22
STEP_HALF_PERIOD_S = 0.0001     # 기존 코드와 같음
DIRECTION = 0                   # 기존 코드와 같음 (반대로 가면 1)

WATCHDOG_S = 2.0
MAX_RUN_S = 60.0


class GpioMotor:
    def __init__(self):
        import gpiod
        chip = gpiod.Chip('pinctrl-rp1', gpiod.Chip.OPEN_BY_LABEL)
        self.dir_line = chip.get_line(DIR_PIN)
        self.step_line = chip.get_line(STEP_PIN)
        self.enable_line = chip.get_line(ENABLE_PIN)
        self.dir_line.request(consumer="dir", type=gpiod.LINE_REQ_DIR_OUT, default_vals=[0])
        self.step_line.request(consumer="step", type=gpiod.LINE_REQ_DIR_OUT, default_vals=[0])
        self.enable_line.request(consumer="enable", type=gpiod.LINE_REQ_DIR_OUT, default_vals=[1])

    def enable(self, on):
        if on:
            self.dir_line.set_value(DIRECTION)
        self.enable_line.set_value(0 if on else 1)

    def step(self):
        self.step_line.set_value(1)
        time.sleep(STEP_HALF_PERIOD_S)
        self.step_line.set_value(0)
        time.sleep(STEP_HALF_PERIOD_S)

    def release(self):
        self.step_line.set_value(0)
        self.enable_line.set_value(1)
        for line in (self.dir_line, self.step_line, self.enable_line):
            line.release()


class FakeMotor:
    def enable(self, on):
        print("[dry-run] enable", on, flush=True)

    def step(self):
        time.sleep(STEP_HALF_PERIOD_S * 2)

    def release(self):
        print("[dry-run] release", flush=True)


class Conveyor:
    def __init__(self, motor):
        self.motor = motor
        self.lock = threading.Lock()
        self.running = False
        self.thread = None
        self.started_at = 0.0
        self.owner = None
        self.last_msg = time.monotonic()

    def _loop(self):
        while self.running:
            self.motor.step()

    def start(self, owner):
        with self.lock:
            self.owner = owner
            if self.running:
                return
            self.motor.enable(True)
            self.running = True
            self.started_at = time.monotonic()
            self.thread = threading.Thread(target=self._loop, daemon=True)
            self.thread.start()
            print("Conveyor started", flush=True)

    def stop(self, why=""):
        with self.lock:
            if not self.running:
                return
            self.running = False
            if self.thread is not None:
                self.thread.join()
            self.motor.enable(False)
            self.owner = None
            print(f"Conveyor stopped {why}", flush=True)

    def run_s(self):
        return round(time.monotonic() - self.started_at, 2) if self.running else 0.0

    def watchdog(self):
        while True:
            time.sleep(0.1)
            if not self.running:
                continue
            if time.monotonic() - self.last_msg > WATCHDOG_S:
                self.stop(f"(watchdog: {WATCHDOG_S}s 동안 메시지 없음)")
            elif self.run_s() > MAX_RUN_S:
                self.stop(f"(최대 {MAX_RUN_S}s)")


CONV = None


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        peer = "%s:%s" % self.client_address
        try:
            for raw in self.rfile:
                CONV.last_msg = time.monotonic()
                try:
                    cmd = json.loads(raw.decode("utf-8")).get("cmd")
                except ValueError:
                    cmd = raw.decode("utf-8", "replace").strip()     # 'start' 같은 평문도 받음
                if cmd == "start":
                    CONV.start(peer)
                elif cmd == "stop":
                    CONV.stop(f"(요청 {peer})")
                elif cmd not in ("status", "ping"):
                    self._reply({"ok": False, "error": f"unknown cmd {cmd!r}"})
                    continue
                self._reply({"ok": True, "running": CONV.running, "run_s": CONV.run_s()})
        except (ConnectionError, OSError):
            pass
        finally:
            if CONV.running and CONV.owner == peer:
                CONV.stop(f"(start한 연결 {peer} 끊김)")

    def _reply(self, obj):
        self.wfile.write((json.dumps(obj) + "\n").encode("utf-8"))
        self.wfile.flush()


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    global CONV
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=9000)
    ap.add_argument("--dry-run", action="store_true", help="GPIO 없이")
    args = ap.parse_args()
    motor = FakeMotor() if args.dry_run else GpioMotor()
    CONV = Conveyor(motor)
    threading.Thread(target=CONV.watchdog, daemon=True).start()
    srv = Server((args.host, args.port), Handler)
    print(f"conveyor server {args.host}:{args.port} (watchdog {WATCHDOG_S}s, max {MAX_RUN_S}s)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("Program terminated", flush=True)
    finally:
        CONV.stop("(종료)")
        motor.release()
        srv.server_close()


if __name__ == "__main__":
    main()
