#!/usr/bin/env python3
"""
컨베이어 단독 시험 + 이송 시간 재기 (RP5 에서 conveyor_server.py 가 돌고 있어야 함).

    python3 tools/conveyor_test.py --host 192.168.0.20 status
    python3 tools/conveyor_test.py --host 192.168.0.20 run 3.0 --speed 0.6
    python3 tools/conveyor_test.py --host 192.168.0.20 stop
    python3 tools/conveyor_test.py --host 192.168.0.20 measure --speed 0.6 --save

measure: 약을 시작점에 두고 Enter → 벨트 시작, 약이 끝 지점(카메라 ROI)에 닿으면 Enter → 걸린 시간 출력.
         --save 면 config.json 의 conveyor.run_seconds 에 (측정값 + 0.3초) 저장.
"""
import argparse
import json
import os
import socket
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def call(host, port, req, timeout=30):
    with socket.create_connection((host, port), timeout=timeout) as s:
        s.sendall((json.dumps(req) + "\n").encode())
        return json.loads(s.makefile().readline() or "{}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", required=True)
    ap.add_argument("--port", type=int, default=5050)
    ap.add_argument("--speed", type=float, default=0.6)
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--save", action="store_true")
    ap.add_argument("cmd", choices=["status", "run", "start", "stop", "measure"])
    ap.add_argument("seconds", nargs="?", type=float, default=3.0)
    a = ap.parse_args()

    if a.cmd == "measure":
        input("약을 컨베이어 시작점에 두고 Enter > ")
        print(call(a.host, a.port, {"cmd": "start", "speed": a.speed}))
        t0 = time.monotonic()
        try:
            input("약이 끝 지점(카메라 영역)에 닿으면 Enter > ")
        finally:
            print(call(a.host, a.port, {"cmd": "stop"}))
        took = round(time.monotonic() - t0, 2)
        print(f"걸린 시간 {took}s (speed {a.speed})")
        if a.save:
            with open(a.config, encoding="utf-8") as f:
                cfg = json.load(f)
            c = cfg.setdefault("conveyor", {})
            c.update({"host": a.host, "port": a.port, "speed": a.speed, "run_seconds": round(took + 0.3, 2)})
            with open(a.config, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
            print(f"[저장] conveyor.run_seconds = {c['run_seconds']} → {a.config}")
        return

    req = {"cmd": a.cmd, "speed": a.speed}
    if a.cmd == "run":
        req["seconds"] = a.seconds
    print(call(a.host, a.port, req, timeout=a.seconds + 10))


if __name__ == "__main__":
    main()
