"""RoboDK 시뮬레이션 한 번에 실행 — RoboDK에서 손으로 열 것 없음.

    python robodk/run_sim.py                 # 새 스테이션 → 로봇 파일 불러오기 → 배치·초기화 → 한 사이클
    python robodk/run_sim.py --loop 3        # 반복 (영상 촬영용)
    python robodk/run_sim.py --init-only     # 초기화까지만
    python robodk/run_sim.py --job controller/sample_job.json
    python robodk/run_sim.py --save robodk/medication_cell.rdk   # 초기화한 스테이션 저장

하는 일
  1) RoboDK 연결 (안 열려 있으면 RoboDK가 자동으로 켜짐)
  2) 새 스테이션 'medication_sim' (기존 스테이션은 탭으로 남음)
  3) robodk/models/ 의 로봇 파일 불러오기
       Dobot-Magician.robot → 'Dobot' 프레임 아래
       SO101.robot          → 'so101' 프레임 아래 (없으면 URDF로 자동 생성: devices.yaml robodk.so101_urdf)
  4) 배치(devices.yaml robodk.layout), Dobot 도구·DB_home, 약, 두 로봇 홈 자세
  5) SO-101 → 컨베이어 → 카메라 판정 → Dobot → 바구니
"""
import argparse
import json
import logging
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "controller"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

from config import load_config                  # noqa: E402

MODELS = HERE / "models"


def find_dobot_file(cfg):
    p = cfg.get("dobot_robot_file")
    if p:
        return Path(p).expanduser()
    hits = sorted(MODELS.glob("*obot*agician*.robot")) or sorted(MODELS.glob("*obot*.robot"))
    hits = [h for h in hits if h.name != "SO101.robot"]
    if not hits:
        raise FileNotFoundError(f"Dobot .robot 파일이 없음 → {MODELS}/Dobot-Magician.robot 에 넣기")
    return hits[0]


def new_station(RDK, name):
    """새 스테이션. API에 AddStation이 없으면 현재 스테이션을 비운다."""
    try:
        RDK.AddStation(name)
    except Exception:  # noqa: BLE001
        st = RDK.ActiveStation()
        for c in st.Childs():
            c.Delete()
        print("(새 스테이션을 못 만들어서 현재 스테이션을 비움)")
    return RDK.ActiveStation()


def init_scene(cfg_all, fresh=True, rebuild_so101=False):
    from robodk import robolink

    import make_so101_robot
    from adapters.robodk_sim import world
    from build_scene import prepare

    cfg = cfg_all.setdefault("robodk", {})
    w = world(cfg)
    RDK = w.connect()
    if fresh:
        new_station(RDK, "medication_sim")
    st = RDK.ActiveStation()

    so_name = w.name("soarm_frame", "so101")
    so101_file = Path(cfg.get("so101_robot_file") or MODELS / "SO101.robot").expanduser()
    if not so101_file.is_file() and (HERE / "SO101.robot").is_file():     # 예전 위치(robodk/SO101.robot)
        so101_file.parent.mkdir(parents=True, exist_ok=True)
        (HERE / "SO101.robot").replace(so101_file)
        print("robodk/SO101.robot → robodk/models/SO101.robot 로 옮김")
    ver = so101_file.with_suffix(".version")
    stale = so101_file.is_file() and (not ver.is_file() or ver.read_text().strip() != make_so101_robot.MODEL_VERSION)
    if stale or rebuild_so101:
        print(f"{so101_file.name}: {'다시 만들라는 옵션' if rebuild_so101 else '예전 모델'} → 새로 만듦")
        so101_file.unlink()
    if not so101_file.is_file():
        urdf = cfg.get("so101_urdf")
        if not urdf:
            raise FileNotFoundError(f"{so101_file} 없음, devices.yaml robodk.so101_urdf 도 비어 있음 "
                                    "(URDF 경로를 적으면 자동으로 만듦)")
        print(f"{so101_file.name} 없음 → URDF로 만드는 중: {urdf}")
        make_so101_robot.make(RDK, urdf, so101_file, "SO101", cfg)

    def load(path, frame_name):
        f = RDK.Item(frame_name, robolink.ITEM_TYPE_FRAME)
        if not f.Valid():
            f = RDK.AddFrame(frame_name, st)
        for c in f.Childs():                           # 같은 프레임에 예전 것이 있으면 교체
            if c.Type() in (robolink.ITEM_TYPE_ROBOT, robolink.ITEM_TYPE_OBJECT):
                c.Delete()
        r = RDK.AddFile(str(path), f)
        if not r.Valid():
            raise RuntimeError(f"불러오기 실패: {path}")
        print(f"불러옴: {path.name} → '{frame_name}' 프레임 ({r.Name()})")
        return f, r

    load(find_dobot_file(cfg), "Dobot")
    so_frame, _ = load(so101_file, so_name)

    db = w.robot("dobot", "Dobot")
    so = prepare(RDK, w, cfg, db, so_frame, layout=True)
    if so is None:
        raise RuntimeError("SO-101 초기화 실패 (위 메시지 참고)")
    return RDK


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--loop", type=int, default=1)
    ap.add_argument("--job")
    ap.add_argument("--init-only", action="store_true")
    ap.add_argument("--keep-station", action="store_true", help="새 스테이션을 만들지 않고 지금 스테이션에서")
    ap.add_argument("--save", help="초기화한 스테이션을 .rdk로 저장")
    ap.add_argument("--rebuild-so101", action="store_true", help="models/SO101.robot을 URDF로 다시 만들기")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")

    cfg = load_config()
    RDK = init_scene(cfg, fresh=not a.keep_station, rebuild_so101=a.rebuild_so101)
    if a.save:
        RDK.Save(str(Path(a.save).expanduser().resolve()))
        print("스테이션 저장:", a.save)
    print("\n초기화 완료")
    if a.init_only:
        return 0

    import demo_cycle
    cfg["robodk"]["reset_scene_on_connect"] = True
    job = json.loads(Path(a.job).read_text(encoding="utf-8")) if a.job else demo_cycle.default_job(cfg["robodk"])
    return demo_cycle.run(cfg, job, a.loop)


if __name__ == "__main__":
    sys.exit(main() or 0)
