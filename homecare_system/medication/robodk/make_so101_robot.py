"""SO-101을 RoboDK 로봇(.robot)으로 만든다 — RoboDK를 연 상태에서 실행.

    python robodk/make_so101_robot.py --urdf <경로>/so101_new_calib.urdf
    python robodk/make_so101_robot.py --check-only     # RoboDK 없이 모델 오차만 계산

방식
  RoboDK의 '6축 산업용 로봇' 형태(DHM 표)에 SO-101을 맞춘다. SO-101은 5축이라 4번 축(J4)은 가짜 관절이고 0°에 고정.
  관절 순서: J1 shoulder_pan, J2 shoulder_lift, J3 elbow_flex, J4 (고정 0), J5 wrist_flex, J6 wrist_roll
  관절 각도는 v2 기구학·URDF와 같은 값(도). 즉 실제 팔/시뮬레이션의 관절값을 그대로 넣으면 같은 자세.
  DHM 값은 URDF 순기구학에 최소제곱으로 맞춘 것 (손끝 위치 오차 최대 약 0.2mm, URDF 범위 안 무작위 자세 기준).
  집게(gripper)는 관절이 아니라 '열린 상태'로 손목에 붙어 있다.
  도구 SO101_TCP = 손끝 접촉점 (v2 kinematics의 contact 점, Z는 손가락 방향).

결과
  - 스테이션에 로봇 'SO101' (+ 도구 SO101_TCP), robodk/models/SO101.robot 저장
  - robodk/run_sim.py 가 이 파일이 없으면 이 스크립트를 자동으로 부른다
  - RoboDK의 순기구학(SolveFK)과 URDF를 비교한 오차 출력 → 몇 mm 이하면 정상
"""
import argparse
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1] / "controller"
sys.path.insert(0, str(ROOT))

# ---- URDF에 맞춘 DHM (Craig) 모델. alpha는 6축 산업용 로봇 고정값 [0,-90,0,-90,90,-90]
SENSES = [-1, 1, 1, 1, 1, -1]
# 로봇 베이스 = 1번 축 바로 아래 책상 높이 (base_link에서 x 38.8mm). 베이스 회전·높이는 θ1·d1에 합침
# → RoboDK에 베이스 오프셋을 주지 않음 (오프셋이 있으면 RoboDK가 부품을 엉뚱한 곳에 붙였음)
D1, A1, A2, A3, D4, D6 = 116.59696, 30.4061, 116.0033, 134.5287, -11.2693, 217.6981
THETA = [-0.007832, -76.032, 78.6111, 0.0542, -92.5787, -138.66]
BASE = [38.81521, -0.03719, 0.0, 0.0, 0.0, 0.0]                  # base_link → 로봇 베이스 (이동만)
TOOL = [1.56825, -0.77327, -53.26891, 0.00227, -0.00036, 11.89348]  # 플랜지 → 손끝 (같은 형식)
ALPHA = [0, -90, 0, -90, 90, -90]
MODEL_VERSION = "2"     # 위 값이 바뀌면 올림 → run_sim.py가 SO101.robot을 다시 만듦

ARM = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]
LINKS = ["base_link", "shoulder_link", "upper_arm_link", "lower_arm_link", None, "wrist_link", "gripper_link"]
J4_LIMIT = 0.5          # 가짜 축: ±0.5°만 허용 (RoboDK IK가 J4를 쓰지 않게)


def pose6(v):
    from scipy.spatial.transform import Rotation
    T = np.eye(4)
    T[:3, :3] = Rotation.from_rotvec(v[3:6]).as_matrix()
    T[:3, 3] = v[:3]
    return T


def _rx(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0, 0], [0, c, -s, 0], [0, s, c, 0], [0, 0, 0, 1.0]])


def _rz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1.0]])


def _t(x=0.0, z=0.0):
    T = np.eye(4)
    T[0, 3], T[2, 3] = x, z
    return T


def dhm_fk(j6, senses=SENSES, theta=THETA):
    """우리 DHM 모델의 플랜지 포즈 (base_link 기준, mm). 오프라인 확인용."""
    a = [0, A1, A2, A3, 0, 0]
    d = [D1, 0, 0, D4, 0, D6]
    T = pose6(BASE)
    for i in range(6):
        T = T @ _rx(math.radians(ALPHA[i])) @ _t(x=a[i]) @ _rz(math.radians(senses[i] * j6[i] + theta[i])) @ _t(z=d[i])
    return T


def urdf_tcp(kin, q5):
    p, R = kin.fk(list(q5))
    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = np.array(p) * 1000
    return T


def samples(n=200, seed=1):
    rng = np.random.default_rng(seed)
    lim = {"shoulder_pan": (-100, 100), "shoulder_lift": (-90, 90), "elbow_flex": (-90, 90),
           "wrist_flex": (-90, 90), "wrist_roll": (-150, 150)}
    return [[rng.uniform(*lim[j]) for j in ARM] for _ in range(n)]


def to6(q5):
    return [q5[0], q5[1], q5[2], 0.0, q5[3], q5[4]]


def check_offline():
    from soarm_lib.kinematics import SO101Kinematics
    kin = SO101Kinematics()
    Tl = pose6(TOOL)
    err = [np.linalg.norm((dhm_fk(to6(q)) @ Tl)[:3, 3] - urdf_tcp(kin, q)[:3, 3]) for q in samples()]
    print(f"DHM 모델 vs URDF 손끝 오차: 평균 {np.mean(err):.2f}mm, 최대 {np.max(err):.2f}mm")
    return max(err)


def safe_delete(item):
    """이미 지워진 물체(MergeItems·BuildMechanism이 가져간 것)는 건너뛴다."""
    try:
        if item.Valid(True):
            item.Delete()
    except Exception:  # noqa: BLE001
        pass


def cleanup(RDK, urdf):
    """지난 실행이 남긴 물체 정리: 'SO101 …' 이름, 스테이션 바로 아래의 URDF STL 이름 물체."""
    from robodk import robolink
    stems = set()
    for vis in urdf.visuals.values():
        for path, _, _ in vis:
            stems.add(Path(path).stem.lower())
            stems.add(Path(path).name.lower())
    st = RDK.ActiveStation()
    n = 0
    for o in RDK.ItemList(robolink.ITEM_TYPE_OBJECT):
        nm = o.Name()
        if nm.startswith("SO101 ") or (o.Parent() == st and nm.lower() in stems):
            safe_delete(o)
            n += 1
    if n:
        print(f"지난 실행이 남긴 물체 {n}개 정리")


def to_mat(T):
    from robodk import robomath
    return robomath.Mat([[float(T[r][c]) for c in range(4)] for r in range(4)])


def from_mat(M):
    return np.array([[M[r, c] for c in range(4)] for r in range(4)], dtype=float)


def link_objects(RDK, urdf_path):
    """링크마다 STL을 불러와 URDF 0자세(= 로봇 관절 0)에 놓고 하나로 합친다."""
    from robodk import robolink

    from adapters.robodk_sim import UrdfLinks, stl_extent
    urdf = UrdfLinks(urdf_path)
    cleanup(RDK, urdf)
    T0 = urdf.links({"gripper": 30.0})                 # 집게는 조금 열린 채로 붙임
    Binv = np.linalg.inv(pose6(BASE))
    Binv[:3, 3] /= 1000.0                              # T0는 m 단위
    T0 = {k: Binv @ v for k, v in T0.items()}          # 로봇 베이스(스테이션 원점) 기준으로
    st = RDK.ActiveStation()
    tmp = Path.home() / ".cache" / "medication_robodk"
    tmp.mkdir(parents=True, exist_ok=True)
    objs = []
    for i, link in enumerate(LINKS):
        names = [link] if link else []
        if link == "gripper_link":
            names.append("moving_jaw_so101_v1_link")
        parts = []
        for ln in names:
            for path, Tv, rgba in urdf.visuals.get(ln, []):
                if not Path(path).is_file():
                    raise FileNotFoundError(f"STL 없음: {path} (URDF 옆에 assets 폴더가 있어야 함)")
                o = RDK.AddFile(path, st)
                if stl_extent(path) < 1.0:
                    o.Scale(1000)
                T = T0[ln] @ Tv
                T = T.copy()
                T[:3, 3] *= 1000
                o.setPoseAbs(to_mat(T))
                if rgba:
                    o.setColor(rgba)
                parts.append(o)
        if not parts:                                   # J4 가짜 축: 손목 위치에 아주 작은 상자
            from build_scene import box_stl
            o = RDK.AddFile(box_stl(tmp / "so101_j4_dummy.stl", 1, 1, 1), st)
            T = T0["wrist_link"].copy()
            T[:3, 3] *= 1000
            o.setPoseAbs(to_mat(T))
            parts.append(o)
        if len(parts) > 1:
            merged = RDK.MergeItems(parts)              # 원본은 RoboDK가 알아서 지움
        else:
            merged = parts[0]
        merged.setName(f"SO101 {'Base' if i == 0 else i}")
        objs.append(merged)
    return objs


def build(RDK, urdf_path, name, home_deg, theta_mode):
    from robodk import robolink
    senses = SENSES
    theta = THETA if theta_mode == 0 else [t * s for t, s in zip(THETA, senses)]
    safe_delete(RDK.Item(name, robolink.ITEM_TYPE_ROBOT))
    objs = link_objects(RDK, urdf_path)
    params = [D1, A1, 0.0, A2, A3, D4, D6] + list(theta)
    lims_lo, lims_hi = [], []
    from adapters.robodk_sim import UrdfLinks
    lim = UrdfLinks(urdf_path).limits
    for j in ARM[:3]:
        lims_lo.append(lim[j][0]), lims_hi.append(lim[j][1])
    lims_lo.append(-J4_LIMIT), lims_hi.append(J4_LIMIT)
    for j in ARM[3:]:
        lims_lo.append(lim[j][0]), lims_hi.append(lim[j][1])
    robot = RDK.BuildMechanism(robolink.MAKE_ROBOT_6DOF, objs, params, [0] * 6, [0] * 6, senses,
                               lims_lo, lims_hi, to_mat(np.eye(4)), to_mat(np.eye(4)), name)
    for o in objs:                                     # BuildMechanism이 복사해 갔으면 원본 정리
        safe_delete(o)
    return robot


def check_robodk(robot, kin, base_included):
    Tl = pose6(TOOL)
    B = pose6(BASE) if base_included else np.eye(4)
    errs = []
    for q in samples(40):
        F = from_mat(robot.SolveFK(to6(q)))
        errs.append(np.linalg.norm((B @ F @ Tl)[:3, 3] - urdf_tcp(kin, q)[:3, 3]))
    return float(np.mean(errs)), float(np.max(errs))


MODELS = Path(__file__).resolve().parent / "models"


def make(RDK, urdf, out=MODELS / "SO101.robot", name="SO101", cfg=None, keep=False):
    """SO-101 로봇을 만들어 out에 저장. keep=False면 스테이션에서는 지움. 반환: (저장 경로, 손끝 오차 최대 mm)."""
    from soarm_lib.kinematics import SO101Kinematics
    cfg = cfg or {}
    urdf = str(Path(urdf).expanduser())
    kin = SO101Kinematics()
    home = [0.0] * 5
    r = kin.ik_topdown(*(v / 1000 for v in cfg.get("so101_home_xyz_mm", [180, 0, 60])))
    if r.ok:
        home = [r.q[j] for j in ARM]
    best, last, robot = None, None, None
    for mode in (0, 1):                                # 관절 방향·오프셋 규약 두 가지 중 맞는 쪽
        robot = build(RDK, urdf, name, home, mode)
        last = mode
        if not robot.Valid():
            raise RuntimeError("BuildMechanism 실패 (RoboDK 버전 확인)")
        for inc in (True, False):
            mean, mx = check_robodk(robot, kin, inc)
            print(f"  규약 {mode}, base {'포함' if inc else '별도'}: 손끝 오차 평균 {mean:.1f}mm, 최대 {mx:.1f}mm")
            if best is None or mx < best[0]:
                best = (mx, mode, inc)
        if best[0] < 2.0:
            break
    mx, mode, inc = best
    if mode != last:                                   # 최선 규약으로 다시 만들기
        robot = build(RDK, urdf, name, home, mode)
    if not inc:
        print("  ※ RoboDK SolveFK가 base 오프셋을 빼고 계산함 (화면 위치에는 영향 없음)")
    print(f"SO101 선택: 규약 {mode} → 손끝 오차 최대 {mx:.1f}mm")
    if mx > 5.0:
        print("⚠ 오차가 큼 — 이 출력 전체를 보내 주세요 (RoboDK DHM 규약이 예상과 다름)")
    robot.AddTool(to_mat(pose6(TOOL)), "SO101_TCP")
    robot.setJoints(to6(home))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    robot.Save(str(out))
    out.with_suffix(".version").write_text(MODEL_VERSION)
    print(f"저장: {out}  (도구 SO101_TCP 포함 / J4는 가짜 축이라 0 고정)")
    if not keep:
        safe_delete(robot)
    return out, mx


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--urdf", help="so101_new_calib.urdf (옆에 assets/). 없으면 devices.yaml robodk.so101_urdf")
    ap.add_argument("--name", default="SO101")
    ap.add_argument("--out", default=str(MODELS / "SO101.robot"))
    ap.add_argument("--check-only", action="store_true")
    a = ap.parse_args()

    check_offline()
    if a.check_only:
        return 0

    from robodk import robolink

    from config import load_config
    cfg = load_config().get("robodk", {})
    urdf = a.urdf or cfg.get("so101_urdf")
    if not urdf:
        print("--urdf 경로를 주세요 (옆에 assets 폴더)")
        return 1
    make(robolink.Robolink(), urdf, a.out, a.name, cfg, keep=True)
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
