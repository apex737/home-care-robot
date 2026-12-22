"""SO-ARM 단독 테스트 (문서의 순서: connect → home → pick_from_slot("A1") → place_on_conveyor → home).

    python tools/test_soarm.py                    # A1 한 번
    python tools/test_soarm.py --slot A2 -n 10    # A2 열 번 (성공률·시간)
    python tools/test_soarm.py --med MED_B        # 손목 카메라 모드: 노란 블록 찾아 집기 → 컨베이어
    python tools/test_soarm.py --goto conveyor_drop.above   # 저장한 자세 하나로만 이동 (look, park도 됨)
    python tools/test_soarm.py --mock             # HW 없이
Ctrl+C: 그 자리 정지 (토크 유지)
"""
import argparse
import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import load_config   # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--slot", default="A1")
    ap.add_argument("--med", default="MED_A", help="약 (손목 카메라 모드: 이 약의 색 블록을 찾음)")
    ap.add_argument("-n", type=int, default=1)
    ap.add_argument("--goto")
    ap.add_argument("--mock", action="store_true")
    a = ap.parse_args()
    cfg = load_config()
    if a.mock:
        from adapters.mock import MockSoArm, MockWorld
        arm = MockSoArm(MockWorld(cfg.get("mock")))
    else:
        scfg = cfg.get("soarm", {})
        if scfg.get("mode", "wrist") == "wrist":
            from adapters.soarm_wrist import WristSoArm
            arm = WristSoArm(scfg)
        else:
            from adapters.soarm_real import RealSoArm
            arm = RealSoArm(scfg)
    signal.signal(signal.SIGINT, lambda *_: (print("\n정지 요청"), arm.stop()))

    def step(name, fn):
        t0 = time.monotonic()
        r = fn()
        print(f"{name:20s} {'OK ' if r.ok else 'FAIL'} {time.monotonic() - t0:5.1f}s  {r.error_code or ''} {r.message}")
        return r

    try:
        if not step("connect", arm.connect).ok:
            return 1
        if a.goto:
            if not hasattr(arm, "goto"):
                print("--goto는 실제 팔에서만")
                return 1
            step(f"goto {a.goto}", lambda: arm.goto(a.goto))
            return 0
        if not step("home", arm.home).ok:
            return 1
        ok_n, times = 0, []
        for i in range(a.n):
            print(f"--- {i + 1}/{a.n} ---")
            t0 = time.monotonic()
            r1 = step(f"pick_from_slot({a.slot})", lambda: arm.pick_from_slot(a.slot, a.med))
            if not r1.ok:
                if r1.error_code == "soarm_grasp_failed" and a.n > 1:
                    input("빈손 — 블록을 다시 놓고 Enter ...")
                    continue
                break
            r2 = step("place_on_conveyor", arm.place_on_conveyor)
            if not r2.ok:
                break
            ok_n += 1
            times.append(time.monotonic() - t0)
            if i < a.n - 1:
                input("컨베이어 위 블록을 집는 곳으로 되돌려 놓고 Enter ...")
        if times:
            print(f"\n성공 {ok_n}/{a.n}, 한 번 평균 {sum(times) / len(times):.1f}s (최대 {max(times):.1f}s)")
    finally:
        arm.close()


if __name__ == "__main__":
    sys.exit(main() or 0)
