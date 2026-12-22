"""Dobot 단독 테스트.

    python tools/test_dobot.py status                  # 좌표·관절·알람·흡착·저장된 자세 (움직이지 않음)
    python tools/test_dobot.py clear-alarms            # 팔을 정상 범위로 옮긴 뒤 알람 해제 (움직이지 않음)
    python tools/test_dobot.py home                    # 저장한 home 자세로 (MOVJ)
    python tools/test_dobot.py firmware-home --execute # 실제 하드웨어 호밍 (리밋까지 움직임, 주변 비우기)
    python tools/test_dobot.py goto conveyor_end       # 저장한 자세 위(lift)까지만 가서 멈춤 (높이 확인용)
    python tools/test_dobot.py suction on|off          # 흡착컵 (명령 62)
    python tools/test_dobot.py gripper close|open|off  # 공압 집게 (명령 63)
    python tools/test_dobot.py pick                    # 끝단 집기
    python tools/test_dobot.py place                   # 바구니에 놓고 홈
    python tools/test_dobot.py cycle                   # home → pick → place
Ctrl+C: 정지 (흡착은 유지)
"""
import argparse
import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from adapters.dobot_real import RealDobot   # noqa: E402
from config import load_config              # noqa: E402


ALARMS = {0x40: "J1 + 리밋", 0x41: "J1 - 리밋", 0x42: "J2(뒷팔) + 리밋", 0x43: "J2(뒷팔) - 리밋",
          0x44: "J3(앞팔) + 리밋", 0x45: "J3(앞팔) - 리밋", 0x46: "J4 + 리밋", 0x47: "J4 - 리밋",
          0x48: "뒷팔·앞팔 사이각 + 리밋", 0x49: "뒷팔·앞팔 사이각 - 리밋"}


def describe(codes):
    return [f"{c}(0x{c:02X} {ALARMS.get(c, '?')})" for c in codes]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["status", "clear-alarms", "home", "firmware-home", "goto", "suction", "gripper", "pick", "place", "cycle"])
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--port")
    a = ap.parse_args()
    cfg = load_config()
    dcfg = dict(cfg.get("dobot", {}))
    if a.port:
        dcfg["port"] = a.port
    d = RealDobot(dcfg)
    r = d.connect()
    print("connect:", r)
    if d.bot is None:
        return 1
    signal.signal(signal.SIGINT, lambda *_: (print("\n정지"), d.stop()))
    b = d.bot
    try:
        if a.cmd == "status":
            print("pose (x,y,z,r):", [round(v, 1) for v in b.pose()])
            print("joints:", [round(v, 1) for v in b.joints()])
            print("alarms:", describe(b.alarms()), " tcp:", b.tcp(), " suction:", b.suction_state())
            print("saved poses:", d.poses)
        elif a.cmd == "clear-alarms":
            print("해제 전:", describe(b.alarms()))
            left = b.clear_alarms()
            print("해제 후:", describe(left) if left else "알람 없음")
            if left:
                print("→ 아직 남은 알람: 팔이 아직 관절 범위 밖. 잠금 해제 버튼을 누르고 팔을 더 안쪽으로 옮긴 뒤 다시")
        elif a.cmd == "firmware-home":
            if not a.execute:
                print("실제 호밍은 리밋까지 움직임. 주변을 비우고 --execute를 붙이세요")
                return 0
            print(b.firmware_home())
        elif a.cmd == "home":
            print(d.home())
        elif a.cmd == "goto":
            from drivers.dobot_magician import MODE_MOVJ
            (p,) = d._need(a.arg)
            print("위로:", b.move(d._above(p), MODE_MOVJ, d.timeout))
        elif a.cmd == "suction":
            b.suction(a.arg == "on")
            print("suction 상태(제어, 흡입):", b.suction_state(), " — 펌프 소리가 나는지 확인")
        elif a.cmd == "gripper":
            b.gripper(a.arg or "close")
            print("gripper 상태(제어, 쥠):", b.gripper_state(), " — 펌프 소리·집게 움직임 확인")
        elif a.cmd == "pick":
            print(d.pick_from_conveyor_end())
        elif a.cmd == "place":
            print(d.place_into_robot_basket())
        elif a.cmd == "cycle":
            for name, fn in (("home", d.home), ("pick", d.pick_from_conveyor_end),
                             ("place", d.place_into_robot_basket)):
                t0 = time.monotonic()
                res = fn()
                print(f"{name}: {res}  ({time.monotonic() - t0:.1f}s)")
                if not res.ok:
                    break
    finally:
        d.close()


if __name__ == "__main__":
    sys.exit(main() or 0)
