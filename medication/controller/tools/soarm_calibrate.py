"""새 SO-ARM 보정 파일 만들기 — 모터 EEPROM은 읽기만 하고 절대 쓰지 않는다.

    python tools/soarm_calibrate.py                       # 이름 med_follower_arm, 포트 자동
    python tools/soarm_calibrate.py --name med_follower_arm --port /dev/ttyACM0

순서:
  1) 모터 6개 응답 확인 (ID 1~6, 1Mbps, 모델 STS3215)
  2) 모터에 저장된 영점(Homing_Offset)을 읽음 — 이 값이 바뀌면 다음 연결 때 거부된다(다른 팔 파일 실수 방지)
  3) 토크 OFF → 팔을 손으로 받치고, 관절마다 '천천히 끝까지' 양쪽으로 움직임. 화면의 min/max가 늘어난다
     (그리퍼도 완전히 열고 완전히 닫기). 다 했으면 Enter
  4) 그리퍼를 '끝까지 연' 상태로 잡고 Enter → 열림 방향 저장
  5) config/soarm/<이름>.json, config/soarm/gripper.json 저장 (기존 파일은 .bak으로 백업)

각도 0° = 측정한 min/max의 가운데. 지난번 팔과 같은 방식(직접 잰 min/max)이다.
"""
import argparse
import json
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from adapters.soarm_real import find_port          # noqa: E402
from config import load_config, path                # noqa: E402

DEG = 360 / 4095


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", default=None, help="파일 이름(확장자 없이). 기본: devices.yaml soarm.calibration")
    ap.add_argument("--port")
    a = ap.parse_args()
    from soarm_lib.feetech_bus import SO101_MOTORS, FeetechBus

    cfg = load_config().get("soarm", {})
    calib_path = path(cfg.get("calibration", "config/soarm/med_follower_arm.json"))
    if a.name:
        calib_path = calib_path.with_name(a.name + ".json")
    grip_path = path(cfg.get("gripper_file", "config/soarm/gripper.json"))
    port = a.port or find_port(cfg.get("port", "auto"))
    print(f"포트 {port} → 저장 {calib_path}")

    bus = FeetechBus(port).connect()          # 6개 ping (실패하면 원인 안내 후 종료)
    print("모터 6개 응답 OK")
    try:
        offsets = {m: c.homing_offset for m, c in bus.read_calibration().items()}
        print("모터 영점(Homing_Offset, 읽기만):", offsets)
        names = list(SO101_MOTORS)

        input("\n팔을 손으로 받치세요. Enter를 누르면 토크를 끕니다 ...")
        bus.disable_torque(names, num_retry=3)
        pos = {k: int(v) for k, v in bus.sync_read("Present_Position", names, num_retry=3).items()}
        lo, hi = dict(pos), dict(pos)
        done = threading.Event()
        threading.Thread(target=lambda: (sys.stdin.readline(), done.set()), daemon=True).start()
        print("관절마다 천천히 양쪽 끝까지 움직이세요 (그리퍼: 완전히 열기·닫기). 끝나면 Enter\n")
        while not done.is_set():
            try:
                pos = {k: int(v) for k, v in bus.sync_read("Present_Position", names, num_retry=1).items()}
            except ConnectionError:
                continue
            for m in names:
                lo[m], hi[m] = min(lo[m], pos[m]), max(hi[m], pos[m])
            line = "  ".join(f"{m[:8]}:{lo[m]:4d}~{hi[m]:4d}({(hi[m] - lo[m]) * DEG:5.1f}°)" for m in names)
            print("\r" + line, end="", flush=True)
            time.sleep(0.05)
        print("\n")

        input("그리퍼를 '끝까지 연' 상태로 잡고 Enter ...")
        g = int(bus.read("Present_Position", "gripper", num_retry=3))
        open_is_high = g > (lo["gripper"] + hi["gripper"]) / 2
        print(f"그리퍼 연 위치 {g} → open_is_high={open_is_high}")

        problems = []
        for m in names:
            span = (hi[m] - lo[m]) * DEG
            if m != "wrist_roll" and (lo[m] < 50 or hi[m] > 4045):
                problems.append(f"{m}: 범위가 0/4095 경계에 걸침({lo[m]}~{hi[m]}) — 이 팔의 영점 설정이 달라 각도 환산이 깨질 수 있음")
            if span < 60:
                problems.append(f"{m}: 범위 {span:.0f}° — 끝까지 안 움직였거나 걸림")
        for p in problems:
            print("⚠", p)
        if problems and input("그래도 저장? (y/N) ").strip().lower() != "y":
            print("저장 안 함")
            return 1

        data = {m: {"id": SO101_MOTORS[m], "drive_mode": 0, "homing_offset": int(offsets[m]),
                    "range_min": int(lo[m]), "range_max": int(hi[m])} for m in names}
        calib_path.parent.mkdir(parents=True, exist_ok=True)
        for p in (calib_path, grip_path):
            if p.is_file():
                p.replace(p.with_suffix(p.suffix + f".{time.strftime('%m%d_%H%M%S')}.bak"))
        calib_path.write_text(json.dumps(data, indent=4))
        grip_path.write_text(json.dumps({"open_is_high": bool(open_is_high)}))
        print(f"저장: {calib_path}\n      {grip_path}")
        print("\n토크는 꺼진 상태입니다. 팔을 내려놓고, 다음은 tools/measure_pose.py soarm 으로 자세 저장")
    finally:
        bus.disconnect(disable_torque=False)


if __name__ == "__main__":
    sys.exit(main() or 0)
