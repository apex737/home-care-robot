#!/usr/bin/env python3
"""
컨베이어 TCP 서버 — 라즈베리파이 5 에서 실행. 약품 제어기(노트북)가 TCP 로 명령한다.

    python3 conveyor_server.py                       # 기본: GPIO 모터 (설정은 아래 MOTOR_*)
    python3 conveyor_server.py --backend fake        # 모터 없이 프로토콜만 시험 (노트북에서도 됨)
    python3 conveyor_server.py --port 5050

프로토콜: 한 줄 JSON 요청 → 한 줄 JSON 응답 (drivers/conveyor.py 와 같음)
  {"cmd": "run", "seconds": 3.0, "speed": 0.6}   다 돌고 멈춘 뒤 응답
  {"cmd": "start", "speed": 0.6} / {"cmd": "stop"} / {"cmd": "status"}

안전:
  - 연결이 끊기거나 오류가 나면 모터를 멈춘다.
  - start 로 켠 뒤 MAX_RUN_SECONDS 안에 stop 이 없으면 스스로 멈춘다(노트북이 죽어도 계속 돌지 않게).
  - 서버 종료(Ctrl+C) 시 모터를 멈춘다.

모터 연결은 실습 때 SSH 로 돌렸던 방식에 맞춰 GpioMotor 를 고친다.
지금 값(gpiozero Motor + PWM)은 L298N 같은 일반 DC 모터 드라이버 기준의 자리표시다.
"""
import argparse
import json
import socketserver
import threading
import time

# ---- 모터 연결 (실습 코드에 맞춰 바꿀 곳) -------------------------------------
MOTOR_FORWARD_PIN = 17     # BCM 번호
MOTOR_BACKWARD_PIN = 27
MOTOR_ENABLE_PIN = 22      # PWM(속도). 드라이버에 EN 핀이 없으면 None
MAX_RUN_SECONDS = 20.0     # start 후 stop 이 없으면 이 시간 뒤 자동 정지
# ------------------------------------------------------------------------------


def log(msg):
    print(f"{time.strftime('%H:%M:%S')} [conveyor] {msg}", flush=True)


class FakeMotor:
    def on(self, speed):
        log(f"(fake) 모터 ON speed={speed}")

    def off(self):
        log("(fake) 모터 OFF")


class GpioMotor:
    def __init__(self):
        from gpiozero import Motor  # RP5: sudo apt install python3-gpiozero python3-lgpio
        self.motor = Motor(forward=MOTOR_FORWARD_PIN, backward=MOTOR_BACKWARD_PIN,
                           enable=MOTOR_ENABLE_PIN, pwm=True)

    def on(self, speed):
        self.motor.forward(max(0.0, min(1.0, speed)))

    def off(self):
        self.motor.stop()


class Conveyor:
    def __init__(self, motor):
        self.motor = motor
        self.lock = threading.Lock()
        self.state = "stopped"
        self.watchdog = None

    def start(self, speed):
        with self.lock:
            self.motor.on(speed)
            self.state = "running"
            self._arm_watchdog()

    def stop(self):
        with self.lock:
            self.motor.off()
            self.state = "stopped"
            if self.watchdog:
                self.watchdog.cancel()
                self.watchdog = None

    def run(self, seconds, speed):
        seconds = max(0.0, min(float(seconds), MAX_RUN_SECONDS))
        self.start(speed)
        try:
            time.sleep(seconds)
        finally:
            self.stop()

    def _arm_watchdog(self):
        if self.watchdog:
            self.watchdog.cancel()
        self.watchdog = threading.Timer(MAX_RUN_SECONDS, self._timeout)
        self.watchdog.daemon = True
        self.watchdog.start()

    def _timeout(self):
        log(f"{MAX_RUN_SECONDS}s 동안 stop 이 없어 자동 정지")
        self.stop()


CONVEYOR = None


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        peer = self.client_address[0]
        for raw in self.rfile:
            try:
                req = json.loads(raw.decode() or "{}")
                cmd = req.get("cmd")
                speed = float(req.get("speed", 0.6))
                if cmd == "run":
                    log(f"{peer} run {req.get('seconds')}s speed={speed}")
                    CONVEYOR.run(req.get("seconds", 0), speed)
                elif cmd == "start":
                    log(f"{peer} start speed={speed}")
                    CONVEYOR.start(speed)
                elif cmd == "stop":
                    log(f"{peer} stop")
                    CONVEYOR.stop()
                elif cmd != "status":
                    raise ValueError(f"unknown cmd: {cmd}")
                resp = {"ok": True, "state": CONVEYOR.state}
            except Exception as e:
                CONVEYOR.stop()
                resp = {"ok": False, "error": f"{type(e).__name__}: {e}", "state": CONVEYOR.state}
            self.wfile.write((json.dumps(resp) + "\n").encode())


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    global CONVEYOR
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=5050)
    ap.add_argument("--backend", choices=["gpio", "fake"], default="gpio")
    a = ap.parse_args()
    CONVEYOR = Conveyor(GpioMotor() if a.backend == "gpio" else FakeMotor())
    CONVEYOR.stop()
    log(f"대기 {a.host}:{a.port} backend={a.backend} (Ctrl+C 로 종료)")
    with Server((a.host, a.port), Handler) as srv:
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            CONVEYOR.stop()
            log("종료")


if __name__ == "__main__":
    main()
