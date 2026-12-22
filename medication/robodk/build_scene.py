"""RoboDK 스테이션 준비 — RoboDK를 연 상태에서 실행.

    python robodk/build_scene.py              # 없는 것만 만든다 (있는 프레임·타깃은 건드리지 않음)
    python robodk/build_scene.py --reset      # 약 물체만 지우고 슬롯에 다시 놓기
    python robodk/build_scene.py --layout     # SO-101·슬롯·컨베이어·Dobot·바구니 위치와 자세를 devices.yaml robodk.layout 대로 다시 배치
    python robodk/build_scene.py --so101-urdf ~/Downloads/SO101/so101_new_calib.urdf
                                              # SO-101 모양을 URDF의 STL로 직접 다시 만들기 (assets 폴더가 옆에 있어야 함)

먼저 RoboDK에서 손으로 할 것 (robodk/README.md):
  1) Dobot Magician: 라이브러리 .robot 파일 열기 (로봇 이름에 'Dobot'이 들어가면 됨)
  2) SO-101: URDF Importer 애드인으로 so101_new_calib.urdf(+assets 폴더)를 가져오기 → 'so101' 프레임 아래 링크 물체들

배치 (--layout, 또는 프레임이 하나라도 없을 때):
  - 책상 윗면 = z 0. SO-101 베이스 → 슬롯(책상 위) → 컨베이어(벨트 윗면 conveyor_top_mm, 진행 방향 = 프레임 X)
    → 끝단에서 벨트 방향으로 dobot_dist_mm 더 간 곳에 Dobot(끝단을 바라봄) → Dobot 옆 바구니
  - Dobot이 끝단·바구니에 안 닿으면 거리를 바꿔 가며 닿는 곳을 찾음
  - DB_home = robodk.layout.dobot_home_deg (없으면 라이브러리 홈 관절값), Dobot과 SO-101을 홈 자세로
  - 보이는 모양(벨트, 바구니)은 다시 만듦
  - Dobot에 도구(TCP)가 없으면 하나 추가 (devices.yaml robodk.dobot_tcp_mm)
  - 슬롯마다 약 물체 (MED_A 빨강, MED_B 노랑)
  - SO-101은 교시할 것 없음: 링크 물체를 v2 기구학(IK)으로 움직이고, 마지막에 홈 자세로 조립해서 보여 줌
"""
import argparse
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "controller"
sys.path.insert(0, str(ROOT))

from config import load_config            # noqa: E402

DEFAULT_LAYOUT = {
    "so101": [0, 0, 0],                       # 스테이션 기준 x, y, yaw(도)
    "slots": {"A1": [190, 70], "A2": [130, 150]},   # 이하 so101 기준 (mm)
    "conveyor_start": [170, -110],
    "conveyor_dir_deg": -90,
    "conveyor_length_mm": 450,
    "conveyor_top_mm": 20,
    "conveyor_width_mm": 80,
    "dobot_dist_mm": 200,                     # 끝단 → Dobot 베이스 (벨트 방향)
    "basket": [0, 200, 0],                    # Dobot 기준 x(앞), y(왼), 바구니 바닥 z(책상 기준)
    "dobot_home_deg": None,
}
FRAME_NAMES = ("Slot_A1", "Slot_A2", "Conveyor_start", "Conveyor_end", "Basket")


def box_stl(path, sx, sy, sz):
    """바닥 중심이 원점인 상자 STL."""
    x, y = sx / 2, sy / 2
    v = [(-x, -y, 0), (x, -y, 0), (x, y, 0), (-x, y, 0), (-x, -y, sz), (x, -y, sz), (x, y, sz), (-x, y, sz)]
    f = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
         (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    out = ["solid box"]
    for a, b, c in f:
        out += ["facet normal 0 0 0", "outer loop"] + [f"vertex {v[i][0]} {v[i][1]} {v[i][2]}" for i in (a, b, c)] + \
               ["endloop", "endfacet"]
    out.append("endsolid box")
    Path(path).write_text("\n".join(out))
    return str(path)


def _layout(cfg):
    lay = dict(DEFAULT_LAYOUT)
    lay.update(cfg.get("layout") or {})
    return lay


def _frame(RDK, name, parent):
    from robodk import robolink
    f = RDK.Item(name, robolink.ITEM_TYPE_FRAME)
    if not f.Valid():
        f = RDK.AddFrame(name, parent)
    return f


def _shape(RDK, name, size, color, parent, pose):
    """보기용 상자 (있으면 지우고 새로)."""
    from robodk import robolink
    old = RDK.Item(name, robolink.ITEM_TYPE_OBJECT)
    if old.Valid():
        old.Delete()
    tmp = Path.home() / ".cache" / "medication_robodk"
    tmp.mkdir(parents=True, exist_ok=True)
    obj = RDK.AddFile(box_stl(tmp / f"{name}.stl", *size), parent)
    obj.setName(name)
    obj.setColor(color)
    obj.setPoseAbs(pose)
    return obj


def apply_layout(RDK, w, cfg, db, so_frame):
    from robodk import robolink, robomath

    from adapters.robodk_sim import dobot_down_pose, dobot_reachable, pose_xyz_yaw
    lay = _layout(cfg)
    st = RDK.ActiveStation()
    top = float(lay["conveyor_top_mm"])
    L = float(lay["conveyor_length_mm"])
    pill = w.pill_size

    S = pose_xyz_yaw(lay["so101"][0], lay["so101"][1], 0, lay["so101"][2] if len(lay["so101"]) > 2 else 0)
    so_frame.setPoseAbs(S)
    for slot, xy in lay["slots"].items():
        _frame(RDK, f"Slot_{slot}", st).setPoseAbs(S * robomath.transl(xy[0], xy[1], 0))
    start = S * pose_xyz_yaw(lay["conveyor_start"][0], lay["conveyor_start"][1], top, lay["conveyor_dir_deg"])
    end = start * robomath.transl(L, 0, 0)
    _frame(RDK, w.name("conveyor_start", "Conveyor_start"), st).setPoseAbs(start)
    _frame(RDK, w.name("conveyor_end", "Conveyor_end"), st).setPoseAbs(end)
    _shape(RDK, "Conveyor_belt", (L + 100, float(lay["conveyor_width_mm"]), max(top, 2.0)), [0.3, 0.3, 0.3, 1],
           st, start * robomath.transl(L / 2, 0, -max(top, 2.0)))
    print(f"배치: so101 {lay['so101']}, 슬롯 {lay['slots']}, 컨베이어 {lay['conveyor_start']} → "
          f"방향 {lay['conveyor_dir_deg']}° 길이 {L:.0f} 높이 {top:.0f}")

    for n in ("DB_conv_above", "DB_conv", "DB_basket_above", "DB_basket"):     # 옛 위치로 교시한 타깃은 지움
        old = RDK.Item(n, robolink.ITEM_TYPE_TARGET)
        if old.Valid():
            old.Delete()
            print("옛 타깃 지움:", n)

    # DB_home 먼저 (Dobot 목표 자세가 홈 자세 기준)
    home = lay.get("dobot_home_deg")
    t = RDK.Item("DB_home", robolink.ITEM_TYPE_TARGET)
    if not t.Valid():
        t = RDK.AddTarget("DB_home", st, db)
        t.setAsJointTarget()
    t.setJoints(home if home else db.JointsHome())
    db.setJoints(t.Joints())

    basket_f = _frame(RDK, w.name("basket", "Basket"), st)
    bx, by, bz = (list(lay["basket"]) + [0, 0, 0])[:3]
    d0 = float(lay["dobot_dist_mm"])
    lift = float(cfg.get("dobot_lift_mm", 50))
    chosen, bad = None, []
    for d in [d0] + [x for x in range(140, 300, 20) if x != d0]:
        D = end * robomath.transl(d, 0, -top) * robomath.rotz(math.pi)      # 책상 위, 끝단을 바라봄
        db.Parent().setPoseAbs(D)
        B = D * robomath.transl(bx, by, bz)
        basket_f.setPoseAbs(B)
        bad = [n for n, P, dz in (("끝단 위", end, pill + lift), ("끝단", end, pill),
                                   ("바구니 위", B, lift), ("바구니", B, 0))
               if not dobot_reachable(w, db, dobot_down_pose(w, db, P, dz))]
        if not bad:
            chosen = d
            break
    if chosen is None:
        D = end * robomath.transl(d0, 0, -top) * robomath.rotz(math.pi)
        db.Parent().setPoseAbs(D)
        basket_f.setPoseAbs(D * robomath.transl(bx, by, bz))
        print(f"⚠ Dobot이 어떤 거리에서도 다 닿지 않음 (거리 {d0:.0f}mm 기준 안 닿는 곳: {bad}) "
              "— layout.basket이나 conveyor_top_mm 조정")
    else:
        print(f"Dobot: 끝단에서 {chosen:.0f}mm (끝단을 바라봄), 바구니는 Dobot 기준 {[bx, by, bz]}"
              + ("" if chosen == d0 else f"  ※ {d0:.0f}mm에선 안 닿아서 바꿈 → layout.dobot_dist_mm: {chosen:.0f}"))
    _shape(RDK, "Basket_box", (120, 120, 5), [0.55, 0.35, 0.2, 1], st,
           basket_f.PoseAbs() * robomath.transl(0, 0, -5))


def check_reach(w, so, db):
    """SO-101이 슬롯·컨베이어 시작점에 닿는지 (IK) 확인해서 알려 줌."""
    half = w.pill_size / 2
    names = [f"Slot_{s}" for s in w.slots] + [w.name("conveyor_start", "Conveyor_start")]
    for n in names:
        try:
            so._ik_to_frame(w.frame(n), half)
            so._above(w.frame(n), half)
            print(f"  SO-101 → {n}: 닿음")
        except Exception as e:  # noqa: BLE001
            print(f"  ⚠ SO-101 → {n}: {e}")


def prepare(RDK, w, cfg, db, so_frame, layout=False):
    """Dobot 도구·DB_home, 배치(layout=True거나 프레임이 없을 때), 약, 두 로봇 홈 자세."""
    from robodk import robolink, robomath

    from adapters.robodk_sim import SimSoArm
    station = RDK.ActiveStation()
    tool = db.getLink(robolink.ITEM_TYPE_TOOL)
    if not tool.Valid():
        z = float(cfg.get("dobot_tcp_mm", 60))
        db.AddTool(robomath.transl(0, 0, z), "Dobot_TCP")
        print(f"Dobot에 도구 추가 (TCP z={z}mm) — 흡착컵 끝·Z가 아래를 보게 RoboDK에서 확인/수정")
    if not RDK.Item("DB_home", robolink.ITEM_TYPE_TARGET).Valid():
        t = RDK.AddTarget("DB_home", station, db)
        t.setAsJointTarget()
        t.setJoints(db.JointsHome())
        print("관절 타깃 추가: DB_home (라이브러리 홈)")
    need_layout = layout or not all(RDK.Item(n, robolink.ITEM_TYPE_FRAME).Valid() for n in FRAME_NAMES)
    if need_layout:
        apply_layout(RDK, w, cfg, db, so_frame)
    db.setJoints(RDK.Item("DB_home", robolink.ITEM_TYPE_TARGET).Joints())

    w.reset_scene()
    so = SimSoArm(cfg)
    r = so.connect()
    print("SO-101 연결:", r.message)
    if r.ok:
        print("SO-101 홈:", so.home().message)
        check_reach(w, so, db)
    return so if r.ok else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--layout", action="store_true", help="위치·자세를 robodk.layout 대로 다시 배치")
    ap.add_argument("--so101-urdf", help="SO-101 URDF 경로 (옆에 assets/ STL 폴더). 주면 so101 프레임 안을 새로 만든다")
    a = ap.parse_args()

    from robodk import robolink, robomath

    from adapters.robodk_sim import SimSoArm, rebuild_so101, world

    cfg = load_config().get("robodk", {})
    w = world(cfg)
    RDK = w.connect()
    if a.reset:
        w.reset_scene()
        print("약 물체를 슬롯에 다시 놓음")
        return 0

    try:
        db = w.robot("dobot", "Dobot")
    except RuntimeError as e:
        print(e, "— Dobot .robot 파일을 연 뒤 다시 실행")
        return 1
    urdf = a.so101_urdf or cfg.get("so101_urdf")
    if urdf:
        n = rebuild_so101(w, str(Path(urdf).expanduser()), w.name("soarm_frame", "so101"))
        print(f"SO-101 다시 만듦: STL {n}개 → so101 프레임 아래 SO101_<링크> 프레임")
    so_frame = RDK.Item(w.name("soarm_frame", "so101"), robolink.ITEM_TYPE_FRAME)
    if not so_frame.Valid():
        print("'so101' 프레임이 없음 — URDF Importer로 SO-101을 가져온 뒤 다시 실행 "
              "(이름이 다르면 devices.yaml robodk.names.soarm_frame)")
        return 1

    prepare(RDK, w, cfg, db, so_frame, layout=a.layout)
    print("\n완료. 배치를 바꾸려면 devices.yaml robodk.layout 수정 후 --layout 다시 실행\n"
          "다음: python robodk/demo_cycle.py")
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
