"""현재 자세를 설정 파일에 저장 (손으로 옮겨 놓고 이름 입력 + Enter).

    python tools/measure_pose.py soarm     → config/soarm_poses.yaml (관절 각도, 도)
    python tools/measure_pose.py dobot     → config/dobot_poses.yaml ([x, y, z, r], mm·도)

SO-ARM 이름:   home | slots.A1.above | slots.A1.grasp | slots.A2.above | slots.A2.grasp
               conveyor_drop.above | conveyor_drop.release
  - 토크를 끈 상태에서 손으로 자세를 잡는다 (팔을 받칠 것). 끝나면 토크는 꺼진 채로 종료.
  - grasp: 그리퍼가 약을 감쌀 수 있는 높이·각도 / above: 그 위 3~5cm (약·슬롯에 안 닿게)
  - release: 컨베이어 벨트 위 1~2cm (그리퍼를 열었을 때 약이 굴러가지 않을 높이)
Dobot 이름:   home | conveyor_end | basket | via_to_basket (경유점, 여러 번 입력하면 목록에 추가)
  - 팔뚝의 잠금 해제 버튼을 누른 채 손으로 옮긴다
  - conveyor_end: 흡착컵이 끝단에 멈춘 약 윗면에 살짝 닿는 높이 / basket: 바구니 안 놓는 높이

입력: 이름 + Enter = 저장,  p + Enter = 현재 값만 보기,  q + Enter = 종료
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import get_nested, load_config, load_yaml, path, save_yaml, set_nested   # noqa: E402

SOARM_NAMES = {"home", "conveyor_drop.above", "conveyor_drop.release"}
DOBOT_NAMES = {"home", "conveyor_end", "basket", "via_to_basket"}


def soarm(cfg):
    from adapters.soarm_real import find_port
    from soarm_lib.arm import Arm
    scfg = cfg.get("soarm", {})
    calib = path(scfg.get("calibration", "config/soarm/med_follower_arm.json"))
    poses_file = scfg.get("poses_file", "config/soarm_poses.yaml")
    arm = Arm(find_port(scfg.get("port", "auto")), robot_id=calib.stem, calibration=calib,
              gripper_config=path(scfg.get("gripper_file", "config/soarm/gripper.json")))
    arm.connect()
    try:
        input("팔을 받치세요. Enter → 팔 관절 토크 OFF ...")
        arm.torque_off()
        while True:
            name = input("\n자세 이름 (p=보기, q=종료): ").strip()
            if name == "q":
                break
            q = {k: round(v, 2) for k, v in arm.read_deg().items()}
            if name == "p" or not name:
                print(q)
                continue
            ok_name = name in SOARM_NAMES or (name.startswith("slots.") and name.split(".")[-1] in ("above", "grasp")
                                              and len(name.split(".")) == 3)
            if not ok_name:
                print("이름 형식: home / slots.<슬롯>.above|grasp / conveyor_drop.above|release")
                continue
            problems = arm.check_targets_deg(q)
            if problems:
                print("⚠ 범위 끝에 너무 가까움 (재생할 때 거부됨):", problems)
            data = load_yaml(poses_file, default={})
            set_nested(data, name, q)
            save_yaml(poses_file, data)
            print(f"저장 {name} = {q}")
    finally:
        arm.close(disable_torque=False)
        print("종료 (토크 꺼진 상태 — 팔을 내려놓으세요)")


def reach_warnings(bot, p, lift, workspace, joint_limits=None):
    """저장하려는 자세(와 그 위 lift)가 제어기 검사(작업 공간·관절 범위)를 통과하는지."""
    from drivers.dobot_magician import DobotError, joint_angles
    tcp_x = bot.tcp()[0]
    out = []
    for label, z in (("자세", p[2]), (f"위 {lift:.0f}mm", p[2] + lift)) if lift else (("자세", p[2]),):
        if workspace:
            lo, hi = workspace["min"], workspace["max"]
            if not all(lo[k] <= v <= hi[k] for k, v in enumerate((p[0], p[1], z))):
                out.append(f"{label}: workspace_mm {lo}~{hi} 밖")
        try:
            joint_angles(p[0], p[1], z, p[3], tcp_x, *( [joint_limits] if joint_limits else []))
        except DobotError as e:
            out.append(f"{label}: {e}")
    return out


def dobot(cfg):
    from adapters.dobot_real import find_port
    from drivers.dobot_magician import Magician
    dcfg = cfg.get("dobot", {})
    poses_file = dcfg.get("poses_file", "config/dobot_poses.yaml")
    bot = Magician(find_port(dcfg.get("port", "auto")))
    try:
        print("알람:", bot.alarms(), " 흡착:", bot.suction_state())
        while True:
            name = input("\n자세 이름 (p=보기, q=종료): ").strip()
            if name == "q":
                break
            p = [round(v, 1) for v in bot.pose()]
            if name == "p" or not name:
                print("x,y,z,r =", p, " joints =", [round(v, 1) for v in bot.joints()])
                w = reach_warnings(bot, p, float(dcfg.get("lift_mm", 50)), dcfg.get("workspace_mm"),
                                   tuple(tuple(v) for v in dcfg["joint_limits"]) if dcfg.get("joint_limits") else None)
                print("  저장 검사(자세·위 lift):", "통과" if not w else "; ".join(w))
                continue
            if name not in DOBOT_NAMES:
                print("이름:", sorted(DOBOT_NAMES))
                continue
            warn = reach_warnings(bot, p, float(dcfg.get("lift_mm", 50)) if name in ("conveyor_end", "basket") else 0,
                                  dcfg.get("workspace_mm"),
                                  tuple(tuple(v) for v in dcfg["joint_limits"]) if dcfg.get("joint_limits") else None)
            if warn:
                print("⚠ 명령으로 보내면 거부될 수 있음:", "; ".join(warn))
                if input("그래도 저장? (y/N) ").strip().lower() != "y":
                    continue
            data = load_yaml(poses_file, default={})
            if name == "via_to_basket":
                data.setdefault("via_to_basket", []).append(p)
            else:
                data[name] = p
            save_yaml(poses_file, data)
            print(f"저장 {name} = {get_nested(data, name)}")
    finally:
        bot.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("device", choices=["soarm", "dobot"])
    a = ap.parse_args()
    cfg = load_config()
    (soarm if a.device == "soarm" else dobot)(cfg)


if __name__ == "__main__":
    main()
