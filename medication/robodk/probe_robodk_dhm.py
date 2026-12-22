"""RoboDK가 6축 로봇 치수(DHM)를 어떻게 해석하는지 재는 스크립트 — RoboDK를 연 상태에서 실행.

    python robodk/probe_robodk_dhm.py

  - 알아보기 쉬운 값(100, 20, 7, 150, 30, 120, 50 …)으로 시험용 로봇 'PROBE'를 만들고
    관절을 하나씩 움직이며 RoboDK가 계산한 각 링크·플랜지 위치를 robodk/probe_out.json에 저장한 뒤 지운다.
  - 스테이션에 SO101 로봇이 있으면 그 로봇과 URDF의 손끝 차이도 같이 잰다.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "controller"))
sys.path.insert(0, str(HERE))


def mat_list(M):
    return [[float(M[r, c]) for c in range(4)] for r in range(4)]


def tiny_objects(RDK, n):
    from build_scene import box_stl
    tmp = Path.home() / ".cache" / "medication_robodk"
    tmp.mkdir(parents=True, exist_ok=True)
    path = box_stl(tmp / "probe_cube.stl", 2, 2, 2)
    out = []
    for i in range(n):
        o = RDK.AddFile(path, RDK.ActiveStation())
        o.setName(f"PROBE_obj{i}")
        out.append(o)
    return out


def main():
    from robodk import robolink, robomath
    RDK = robolink.Robolink()
    res = {}

    # 1) 지금 스테이션의 SO101 vs URDF
    so = RDK.Item("SO101", robolink.ITEM_TYPE_ROBOT)
    if so.Valid():
        import numpy as np

        import make_so101_robot as m
        from soarm_lib.kinematics import SO101Kinematics
        kin = SO101Kinematics()
        rows = []
        for q in m.samples(8):
            F = m.pose6(m.BASE) @ m.from_mat(so.SolveFK(m.to6(q)))      # 로봇 베이스 → base_link
            U = m.urdf_tcp(kin, q) @ np.linalg.inv(m.pose6(m.TOOL))     # URDF 기준 '있어야 할' 플랜지
            rows.append({"q": [float(v) for v in q], "robodk_flange": F.tolist(), "urdf_flange": U.tolist()})
        res["so101"] = rows
        e = [float(np.linalg.norm(np.array(r["robodk_flange"])[:3, 3] - np.array(r["urdf_flange"])[:3, 3])) for r in rows]
        print(f"SO101 플랜지 위치 차이: 평균 {np.mean(e):.1f}mm, 최대 {np.max(e):.1f}mm  (작아야 정상)")
        try:
            res["so101_jointposes_0"] = [mat_list(P) for P in so.JointPoses([0] * 6)]
        except Exception as ex:  # noqa: BLE001
            res["so101_jointposes_err"] = str(ex)

    # 2) 시험용 로봇으로 해석 규칙 측정
    params = [100.0, 20.0, 7.0, 150.0, 30.0, 120.0, 50.0, 0, 0, 0, 0, 0, 0]
    old = RDK.Item("PROBE", robolink.ITEM_TYPE_ROBOT)
    if old.Valid():
        old.Delete()
    objs = tiny_objects(RDK, 7)
    r = RDK.BuildMechanism(robolink.MAKE_ROBOT_6DOF, objs, params, [0] * 6, [0] * 6, [1] * 6,
                           [-180] * 6, [180] * 6, robomath.eye(), robomath.eye(), "PROBE")
    if not r.Valid():
        print("PROBE 로봇 생성 실패")
        return 1
    res["probe_params"] = params
    res["probe"] = []
    tests = [[0] * 6] + [[30 if k == i else 0 for k in range(6)] for i in range(6)]
    for j in tests:
        row = {"j": j, "fk": mat_list(r.SolveFK(j))}
        try:
            row["jp"] = [mat_list(P) for P in r.JointPoses(j)]
        except Exception as ex:  # noqa: BLE001
            row["jp_err"] = str(ex)
        res["probe"].append(row)
    try:
        res["probe_dh"] = str(r.getParam("DHM")) if hasattr(r, "getParam") else None
    except Exception as ex:  # noqa: BLE001
        res["probe_dh_err"] = str(ex)
    r.Delete()
    for o in objs:
        try:
            if o.Valid(True):
                o.Delete()
        except Exception:  # noqa: BLE001
            pass

    out = HERE / "probe_out.json"
    out.write_text(json.dumps(res, indent=1))
    f0 = res["probe"][0]["fk"]
    print("PROBE 관절 0 플랜지 위치:", [round(f0[i][3], 1) for i in range(3)])
    print("저장:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
