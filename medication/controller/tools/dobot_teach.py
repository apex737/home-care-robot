#!/usr/bin/env python3
"""
Dobot 좌표 가르치기 — 팔을 손으로 옮겨 놓고 Enter 를 누르면 현재 좌표를 config.json 에 저장한다.

    python3 tools/dobot_teach.py --port /dev/ttyUSB0 home
    python3 tools/dobot_teach.py --port /dev/ttyUSB0 conveyor_drop
    python3 tools/dobot_teach.py --port /dev/ttyUSB0 slot A1

손으로 옮기기: Dobot 팔뚝의 잠금 해제(Unlock) 버튼을 누른 채 움직이고, 놓으면 그 자리에 고정된다.
  home           평소 대기 위치 (보관함·컨베이어와 부딪히지 않는 높이)
  conveyor_drop  약을 놓는 컨베이어 시작점 (약 바닥이 벨트에 닿는 높이)
  slot A1        보관 슬롯 A1 에서 약을 집는 위치 (흡착컵이 약 윗면에 닿는 높이)
위에서 접근할 때는 이 좌표의 z 에 approach_dz(기본 40mm)를 더한 높이를 거친다.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True, help="예: /dev/ttyUSB0 (ls /dev/ttyUSB* /dev/ttyACM*)")
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("what", choices=["home", "conveyor_drop", "slot", "show"])
    ap.add_argument("slot", nargs="?", help="slot 일 때 슬롯 이름 (A1, B1 …)")
    a = ap.parse_args()
    if a.what == "slot" and not a.slot:
        sys.exit("슬롯 이름이 필요합니다: dobot_teach.py --port ... slot A1")

    from pydobot import Dobot
    dev = Dobot(port=a.port, verbose=False)
    try:
        if a.what == "show":
            while True:
                x, y, z, r, *_ = dev.pose()
                input(f"  현재 [{x:.1f}, {y:.1f}, {z:.1f}, {r:.1f}]  (Enter: 다시 읽기, Ctrl+C: 끝) ")
        input(f"팔을 '{a.what}{' ' + a.slot if a.slot else ''}' 위치에 두고 Enter > ")
        x, y, z, r, *_ = dev.pose()
        point = [round(x, 1), round(y, 1), round(z, 1), round(r, 1)]
        with open(a.config, encoding="utf-8") as f:
            cfg = json.load(f)
        d = cfg.setdefault("dobot", {})
        d["port"] = a.port
        if a.what == "slot":
            d.setdefault("slots", {})[a.slot] = point
        else:
            d[a.what] = point
        with open(a.config, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        print(f"[저장] dobot.{a.what}{'.' + a.slot if a.slot else ''} = {point}  → {a.config}")
    except KeyboardInterrupt:
        print()
    finally:
        dev.close()


if __name__ == "__main__":
    main()
