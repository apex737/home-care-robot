"""RoboDK 단독 시연 — 서버 없이 SO-101 → 컨베이어 → (카메라 판정) → Dobot → 바구니를 RoboDK 안에서 돌린다.

    python robodk/demo_cycle.py                      # 슬롯마다 하나씩 (A1: MED_A, A2: MED_B)
    python robodk/demo_cycle.py --job controller/sample_job.json
    python robodk/demo_cycle.py --loop 3             # 반복 (영상 촬영용)

제어기와 같은 job_runner·단계 규칙을 쓴다 (단계 보고는 화면에만 출력).
RoboDK 화면 녹화: RoboDK 메뉴 Tools → Record Screen (또는 OS 화면 녹화).
"""
import argparse
import json
import logging
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "controller"
sys.path.insert(0, str(ROOT))

from adapters.factory import build             # noqa: E402
from api_client import EventReporter            # noqa: E402
from config import load_config                  # noqa: E402
from job_runner import JobRunner                # noqa: E402


class AlwaysDock:
    def dock_ready(self, max_age_s):
        return True

    def abort_requested(self, job_id):
        return False


def default_job(rcfg):
    slots = rcfg.get("slots") or {"A1": "MED_A", "A2": "MED_B"}
    return {"job_id": "robodk-demo", "command": "prepare_medication", "destination": "robot_basket",
            "items": [{"medication_id": m, "quantity": 1, "storage_slot": s} for s, m in slots.items()]}


def run(cfg, job, loop=1):
    """robodk 어댑터로 job을 loop번 돌린다. 반환: 0 성공 / 1 실패."""
    cfg["adapter"], cfg["adapters"] = "robodk", {}
    rcfg = cfg.setdefault("robodk", {})
    d = build(cfg)
    for name, dev in d.all().items():
        r = dev.connect()
        print(f"[{name}] {'OK' if r.ok else 'FAIL'} {r.message}")
        if not r.ok:
            return 1
    for name in ("soarm", "dobot"):
        r = getattr(d, name).home()
        if not r.ok:
            print(f"[{name}] 홈 실패: {r.message}")
            return 1

    stop = threading.Event()
    for k in range(loop):
        print(f"\n===== {k + 1}/{loop}: {job['items']} =====")
        rep = EventReporter(f"{job['job_id']}-{k + 1}", send=lambda e: None, on_event=lambda e: print(
            f"  #{e['event_seq']:2d} {e['step']:9s} {str(e['device']):8s} {e['status']}"
            + (f"  {e['error']}" if e["error"] else "") + (f"  {e['detail']}" if e["detail"] else "")))
        ok, reason = JobRunner(d, AlwaysDock(), rep, cfg, lambda s: None, stop).run(job)
        print("결과:", "완료" if ok else f"실패 ({reason})")
        if not ok:
            return 1
        if k < loop - 1:
            from adapters.robodk_sim import world
            world(rcfg).reset_scene()
            d.dobot.basket_count = 0
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--job")
    ap.add_argument("--loop", type=int, default=1)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    cfg = load_config()
    job = json.loads(Path(a.job).read_text(encoding="utf-8")) if a.job else default_job(cfg.get("robodk", {}))
    return run(cfg, job, a.loop)


if __name__ == "__main__":
    sys.exit(main())
