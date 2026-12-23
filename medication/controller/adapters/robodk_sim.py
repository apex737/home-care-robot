"""RoboDK 시뮬레이션 어댑터 (devices.yaml adapter: robodk 또는 adapters: {soarm: robodk, ...}).

실제 장비 대신 RoboDK 스테이션 안의 SO-101·Dobot·컨베이어·약을 움직인다. 제어기(main.py)·job_runner·서버 보고는 그대로.
RoboDK가 열려 있고 스테이션이 준비돼 있어야 한다 (robodk/README.md, robodk/build_scene.py).

스테이션 안 이름 (devices.yaml robodk: 에서 바꿀 수 있음)
  로봇            Dobot (이름에 'Dobot'이 들어간 로봇이면 됨)
  SO-101          URDF Importer로 가져온 'so101' 프레임과 그 아래 링크 물체들 (base_link, shoulder_link, ...)
                  → v2 기구학으로 링크를 직접 움직임. 집기·놓기 자세는 프레임 위치에서 IK로 계산
  기준 프레임      Slot_A1, Slot_A2, ..., Conveyor_start, Conveyor_end, Basket   (Z 위쪽, 물건이 놓이는 바닥 중심)
  Dobot 자세      DB_home (관절 타깃). 집기·놓기는 Conveyor_end·Basket 프레임에서 자동 계산
                  (안 닿으면 DB_conv_above, DB_conv, DB_basket_above, DB_basket 관절 타깃을 만들면 그걸 씀)
  약 물체          MED_A..., MED_B... (build_scene.py / connect가 슬롯에 만들어 둠)

동작 규칙은 실제와 같다: 빈손이면 soarm_grasp_failed / dobot_grasp_failed, 타임아웃 없음(시뮬레이션), 재시도 없음.
"""
from __future__ import annotations

import logging
import math
import tempfile
import threading
import time
from pathlib import Path

from .base import ConveyorAdapter, DobotAdapter, SoArmAdapter, VisionAdapter, fail, guarded, ok

log = logging.getLogger(__name__)

COLORS = {"MED_A": [0.9, 0.1, 0.1, 1.0], "MED_B": [0.95, 0.8, 0.1, 1.0]}


def _cube_stl(size_mm):
    """한 변 size_mm 정육면체 STL (바닥 중심이 원점)."""
    h = size_mm / 2
    v = [(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0),
         (-h, -h, size_mm), (h, -h, size_mm), (h, h, size_mm), (-h, h, size_mm)]
    faces = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
             (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    lines = ["solid cube"]
    for a, b, c in faces:
        lines += ["facet normal 0 0 0", "outer loop"] + [f"vertex {v[i][0]} {v[i][1]} {v[i][2]}" for i in (a, b, c)] + \
                 ["endloop", "endfacet"]
    lines.append("endsolid cube")
    path = Path(tempfile.gettempdir()) / f"med_cube_{int(size_mm)}.stl"
    path.write_text("\n".join(lines))
    return str(path)


class SimWorld:
    """RoboDK 연결 하나를 장비 어댑터 4개가 같이 쓴다 (Robolink는 스레드 안전하지 않아 lock)."""

    def __init__(self, cfg):
        self.cfg = cfg or {}
        self.n = dict(self.cfg.get("names") or {})
        self.lock = threading.RLock()
        self.RDK = None
        self.stop_event = threading.Event()
        self.pill_size = float(self.cfg.get("pill_size_mm", 25))
        self.slots = dict(self.cfg.get("slots") or {"A1": "MED_A", "A2": "MED_B"})
        self.counter = 0

    def name(self, key, default):
        return self.n.get(key, default)

    def connect(self):
        from robodk import robolink
        with self.lock:
            if self.RDK is None:
                self.RDK = robolink.Robolink()
            self.stop_event.clear()
            speed = float(self.cfg.get("simulation_speed", 2))
            self.RDK.setSimulationSpeed(speed)
        return self.RDK

    def item(self, name, kind=None, required=True):
        from robodk import robolink
        with self.lock:
            it = self.RDK.Item(name, kind) if kind is not None else self.RDK.Item(name)
            if required and not it.Valid():
                raise RuntimeError(f"RoboDK 스테이션에 '{name}' 없음 (robodk/README.md의 이름 규칙)")
            return it if it.Valid() else None

    def robot(self, key, default):
        """이름이 정확히 같은 로봇, 없으면 이름에 default가 들어간 로봇 (예: 'Dobot Magician')."""
        from robodk import robolink
        name = self.name(key, default)
        r = self.item(name, robolink.ITEM_TYPE_ROBOT, required=False)
        if r is None:
            with self.lock:
                hits = [x for x in self.RDK.ItemList(robolink.ITEM_TYPE_ROBOT) if name.lower() in x.Name().lower()]
            if len(hits) != 1:
                raise RuntimeError(f"RoboDK 로봇 '{name}'을 찾지 못함 (이름에 '{name}'이 들어간 로봇: {[h.Name() for h in hits]})")
            r = hits[0]
        r.setPoseFrame(r.Parent())              # 포즈 = 로봇 베이스 기준
        return r

    def frame(self, name):
        from robodk import robolink
        return self.item(name, robolink.ITEM_TYPE_FRAME)

    def target(self, name, required=False):
        from robodk import robolink
        return self.item(name, robolink.ITEM_TYPE_TARGET, required)

    def pills(self):
        from robodk import robolink
        with self.lock:
            return [o for o in self.RDK.ItemList(robolink.ITEM_TYPE_OBJECT)
                    if o.Name().split("#")[0] in COLORS]

    def spawn(self, med, frame):
        """frame 위에 약 물체 하나."""
        with self.lock:
            obj = self.RDK.AddFile(_cube_stl(self.pill_size), 0)
            self.counter += 1
            obj.setName(f"{med}#{self.counter}")
            obj.setColor(COLORS.get(med, [0.5, 0.5, 0.5, 1]))
            obj.setPoseAbs(frame.PoseAbs())
            return obj

    def reset_scene(self):
        """약을 모두 지우고 슬롯마다 하나씩 다시 놓는다."""
        with self.lock:
            for o in self.pills():
                o.Delete()
            for slot, med in self.slots.items():
                f = self.item(f"Slot_{slot}", required=False)
                if f is not None:
                    self.spawn(med, f)

    @staticmethod
    def dist_xy(a, b):
        pa, pb = a.Pos(), b.Pos()
        return math.hypot(pa[0] - pb[0], pa[1] - pb[1]), abs(pa[2] - pb[2])

    def pill_near(self, pose_abs, radius=30, dz=60):
        from robodk import robolink
        best = None
        for o in self.pills():
            if o.Parent().Type() in (robolink.ITEM_TYPE_TOOL, robolink.ITEM_TYPE_ROBOT):
                continue                       # 이미 로봇이 들고 있는 것
            d, z = self.dist_xy(o.PoseAbs(), pose_abs)
            if d <= radius and z <= dz and (best is None or d < best[0]):
                best = (d, o)
        return best[1] if best else None

    def tcp_abs(self, robot):
        return robot.Parent().PoseAbs() * robot.Pose()

    def attach(self, obj, robot):
        from robodk import robolink
        tool = robot.getLink(robolink.ITEM_TYPE_TOOL)
        obj.setParentStatic(tool if tool.Valid() else robot)

    def detach_to(self, obj, frame, stack=0):
        from robodk import robomath
        obj.setParentStatic(self.RDK.ActiveStation())
        obj.setPoseAbs(frame.PoseAbs() * robomath.transl(0, 0, stack * (self.pill_size + 2)))

    def move(self, robot, target, linear=False):
        if self.stop_event.is_set():
            raise RuntimeError("stop() 요청")
        with self.lock:
            (robot.MoveL if linear else robot.MoveJ)(target, True)

    def stop_robot(self, key, default):
        """다른 스레드에서 부름 → 별도 연결로 Stop."""
        self.stop_event.set()
        try:
            from robodk import robolink
            rdk = robolink.Robolink()
            r = rdk.Item(self.name(key, default), robolink.ITEM_TYPE_ROBOT)
            if r.Valid():
                r.Stop()
        except Exception:  # noqa: BLE001
            pass


_WORLD = None


def world(cfg):
    global _WORLD
    if _WORLD is None:
        _WORLD = SimWorld(cfg)
    return _WORLD


# ---------------------------------------------------------------------- SO-101 (URDF 링크 물체를 직접 움직임)
class UrdfLinks:
    """URDF의 모든 링크 변환 (base_link 기준, m). 관절값은 도(°) — v2 kinematics와 같은 규약."""

    def __init__(self, urdf):
        import xml.etree.ElementTree as ET

        import numpy as np
        from scipy.spatial.transform import Rotation
        self.np = np
        root = ET.parse(str(urdf)).getroot()
        self.joints = []
        for j in root.findall("joint"):
            o = j.find("origin")
            T = np.eye(4)
            T[:3, :3] = Rotation.from_euler("xyz", [float(v) for v in o.get("rpy").split()]).as_matrix()
            T[:3, 3] = [float(v) for v in o.get("xyz").split()]
            ax = j.find("axis")
            axis = np.array([float(v) for v in ax.get("xyz").split()]) if ax is not None else np.zeros(3)
            lim = j.find("limit")
            self.joints.append({"name": j.get("name"), "type": j.get("type"), "parent": j.find("parent").get("link"),
                                "child": j.find("child").get("link"), "T": T, "axis": axis,
                                "lim": (math.degrees(float(lim.get("lower"))), math.degrees(float(lim.get("upper"))))
                                if lim is not None else None})
        self.limits = {j["name"]: j["lim"] for j in self.joints if j["lim"]}
        mats = {}
        for m in root.findall("material"):
            c = m.find("color")
            if c is not None:
                mats[m.get("name")] = [float(v) for v in c.get("rgba").split()]
        self.visuals = {}                     # 링크 → [(STL 경로, 링크 기준 4x4, rgba)]
        base = Path(urdf).resolve().parent
        for link in root.findall("link"):
            for vis in link.findall("visual"):
                mesh = vis.find("geometry/mesh")
                if mesh is None:
                    continue
                o = vis.find("origin")
                T = np.eye(4)
                if o is not None:
                    T[:3, :3] = Rotation.from_euler("xyz", [float(v) for v in o.get("rpy", "0 0 0").split()]).as_matrix()
                    T[:3, 3] = [float(v) for v in o.get("xyz", "0 0 0").split()]
                fn = mesh.get("filename").replace("package://", "")
                mat = vis.find("material")
                rgba = mats.get(mat.get("name")) if mat is not None else None
                self.visuals.setdefault(link.get("name"), []).append((str(base / fn), T, rgba))

    def links(self, q_deg):
        from scipy.spatial.transform import Rotation
        np = self.np
        out = {"base_link": np.eye(4)}
        pending = list(self.joints)
        while pending:
            rest = []
            for j in pending:
                if j["parent"] not in out:
                    rest.append(j)
                    continue
                T = out[j["parent"]] @ j["T"]
                if j["type"] == "revolute":
                    R = np.eye(4)
                    R[:3, :3] = Rotation.from_rotvec(j["axis"] * math.radians(q_deg.get(j["name"], 0.0))).as_matrix()
                    T = T @ R
                out[j["child"]] = T
            if len(rest) == len(pending):
                break
            pending = rest
        return out


def stl_extent(path):
    """STL 좌표의 최대 절댓값 (단위 추정용: 1보다 작으면 m 단위로 보고 1000배)."""
    import struct

    import numpy as np
    data = Path(path).read_bytes()
    if len(data) >= 84:
        n = struct.unpack("<I", data[80:84])[0]
        if 84 + n * 50 == len(data):
            tri = np.frombuffer(data[84:], dtype=np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]), count=n)
            return float(np.abs(tri["v"]).max()) if n else 0.0
    vals = [abs(float(t)) for line in data.decode(errors="ignore").splitlines() if line.strip().startswith("vertex")
            for t in line.split()[1:4]]
    return max(vals) if vals else 0.0


def link_frame_name(link):
    return f"SO101_{link}"


def rebuild_so101(w, urdf_path, frame_name="so101"):
    """URDF의 STL을 직접 불러와 링크 프레임(SO101_<링크>) 아래에 붙인다. 기존 링크 물체·프레임은 지움."""
    from robodk import robolink, robomath
    urdf = UrdfLinks(urdf_path)
    RDK = w.RDK
    root = RDK.Item(frame_name, robolink.ITEM_TYPE_FRAME)
    if not root.Valid():
        root = RDK.AddFrame(frame_name, RDK.ActiveStation())
    with w.lock:
        for c in root.Childs():                       # URDF Importer가 만든 물체, 예전 링크 프레임
            c.Delete()
        made = 0
        T0 = urdf.links({})
        for link in T0:
            lf = RDK.AddFrame(link_frame_name(link), root)
            lf.setPose(_mat(T0[link]))
            lf.setVisible(True, False)                 # 프레임 축만 숨기고 안의 모양은 보이게
            for path, Tv, rgba in urdf.visuals.get(link, []):
                if not Path(path).is_file():
                    raise FileNotFoundError(f"STL 없음: {path} (URDF 옆에 assets 폴더가 있어야 함)")
                obj = RDK.AddFile(path, lf)
                if stl_extent(path) < 1.0:            # m 단위 STL → mm
                    obj.Scale(1000)
                obj.setPose(_mat(Tv))
                if rgba:
                    obj.setColor(rgba)
                made += 1
    return made


def _mat(T):
    from robodk import robomath
    M = [[float(T[r][c]) for c in range(4)] for r in range(4)]
    for r in range(3):
        M[r][3] *= 1000.0                       # m → mm
    return robomath.Mat(M)


# make_so101_robot.py의 TOOL과 같은 값 (플랜지 → 손끝, mm + 회전벡터 rad)
SO101_TOOL = [1.56825, -0.77327, -53.26891, 0.00227, -0.00036, 11.89348]


class SimSoArm(SoArmAdapter):
    """RoboDK에 URDF Importer로 들어온 SO-101 링크 물체들(base_link, shoulder_link, ...)을 v2 기구학으로 움직인다.
    집기·놓기 자세는 슬롯·컨베이어 프레임 위치에서 IK(손가락 수직 아래)로 계산 → 교시할 필요 없음."""

    ARM = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]

    def __init__(self, cfg):
        self.w = world(cfg)
        self.held = None
        self.held_off = None
        self.q = None
        self._state = "unknown"

    def slots(self):
        return list(self.w.slots)

    @guarded("soarm_error")
    def connect(self):
        from robodk import robolink

        from soarm_lib.kinematics import URDF_DEFAULT, SO101Kinematics
        self.w.connect()
        self.kin = SO101Kinematics()
        self.urdf = UrdfLinks(URDF_DEFAULT)
        fname = self.w.name("soarm_frame", "so101")
        self.frame = self.w.item(fname, robolink.ITEM_TYPE_FRAME)
        with self.w.lock:
            kids = {c.Name(): c for c in self.frame.Childs()}
            robots = [r for r in self.RDK_robots() if self._under(r, self.frame)]
        need = [n for n in self.urdf.links({}) if n != "gripper_frame_link"]
        self.robot = None
        if robots:                                                 # SO101.robot (make_so101_robot.py) → 관절만 넣으면 됨
            self.robot = robots[0]
            self.objs = {}
        elif all(link_frame_name(n) in kids for n in need):       # build_scene.py --so101-urdf 로 만든 링크 프레임          # build_scene.py --so101-urdf 로 만든 링크 프레임
            self.objs = {n: kids[link_frame_name(n)] for n in need}
        else:                                                      # URDF Importer가 만든 링크 물체 (모양이 어긋날 수 있음)
            self.objs = {n: kids[n] for n in need if n in kids}
            missing = [n for n in need if n not in kids]
            if missing:
                return fail("soarm_error", f"'{fname}' 아래 SO-101 링크가 없음: {missing} — "
                                           "python robodk/build_scene.py --so101-urdf <urdf 경로> 로 만들기")
        if self.w.cfg.get("reset_scene_on_connect", True):
            self.w.reset_scene()
        self.held = None
        self.q = dict(self.w.cfg.get("so101_start_deg") or {})
        self.grip = 35.0
        self._base_abs = None
        self._render()
        if self.robot is not None:
            self._calibrate_base()
        self._state = "ok"
        if self.robot is not None:
            return ok(f"RoboDK SO-101 (로봇 '{self.robot.Name()}')")
        return ok(f"RoboDK SO-101 (URDF 링크 {len(need)}개)")

    def _base(self):
        """URDF base_link의 절대 포즈. 링크 프레임 방식은 so101 프레임, .robot 방식은 RoboDK 손 위치에서 역산한 값."""
        return self._base_abs if self._base_abs is not None else self.frame.PoseAbs()

    def _calibrate_base(self):
        """RoboDK가 실제로 그린 플랜지 위치 → 손끝 → URDF 기구학으로 base_link 위치를 거꾸로 구한다.
        (.robot을 불러올 때 RoboDK가 만드는 베이스 프레임의 위치를 가정하지 않기 위해)"""
        import numpy as np
        from robodk import robomath
        from scipy.spatial.transform import Rotation
        r = self.robot
        with self.w.lock:
            r.setPoseFrame(r.Parent())
            r.setPoseTool(robomath.eye())
            F = r.Parent().PoseAbs() * r.Pose()                  # 플랜지 절대 포즈
        Tt = np.eye(4)
        Tt[:3, :3] = Rotation.from_rotvec(SO101_TOOL[3:]).as_matrix()
        Tt[:3, 3] = SO101_TOOL[:3]
        pos, R = self.kin.fk([self.q.get(j, 0.0) for j in self.ARM])
        Tu = np.eye(4)
        Tu[:3, :3] = R
        Tu[:3, 3] = np.array(pos) * 1000
        tcp_abs = F * robomath.Mat(Tt.tolist())
        base_abs = tcp_abs * robomath.invH(robomath.Mat(Tu.tolist()))
        P = r.Parent()
        p0 = base_abs.Pos()
        if P != self.frame:                                      # 'SO101 Base' 프레임을 옮겨서 바닥을 so101 프레임에 맞춤
            with self.w.lock:
                P.setPoseAbs(self.frame.PoseAbs() * robomath.invH(base_abs) * P.PoseAbs())
                F = P.PoseAbs() * r.Pose()
            base_abs = F * robomath.Mat(Tt.tolist()) * robomath.invH(robomath.Mat(Tu.tolist()))
            print(f"  SO-101 바닥 보정: 어긋남 ({p0[0]:.0f}, {p0[1]:.0f}, {p0[2]:.0f})mm → so101 프레임에 맞춤")
        self._base_abs = base_abs
        p = self._base_abs.Pos()
        print(f"  SO-101 바닥 위치(역산): x={p[0]:.0f} y={p[1]:.0f} z={p[2]:.0f} mm "
              f"(so101 프레임: {[round(v) for v in self.frame.PoseAbs().Pos()]})")

    def RDK_robots(self):
        from robodk import robolink
        return self.w.RDK.ItemList(robolink.ITEM_TYPE_ROBOT)

    @staticmethod
    def _under(item, frame, depth=4):
        """item이 frame 아래(몇 단계 안)에 있는지 — .robot을 불러오면 'SO101 Base' 같은 프레임이 사이에 생김."""
        p = item.Parent()
        for _ in range(depth):
            if p is None or not p.Valid():
                return False
            if p == frame:
                return True
            p = p.Parent()
        return False

    # ---------------------------------------------------------------- 그리기
    def _render(self):
        """링크 프레임 7개를 한 번에 옮기고 화면은 한 번만 그린다.
        (하나씩 setPose 하면 호출마다 RoboDK가 다시 그려서 느리고 뚝뚝 끊김)"""
        q = dict(self.q)
        q["gripper"] = self.grip
        T = self.urdf.links(q)
        items = [obj for name, obj in self.objs.items() if name in T]
        poses = [_mat(T[name]) for name, obj in self.objs.items() if name in T]
        with self.w.lock:
            RDK = self.w.RDK
            RDK.Render(False)                         # 자동 다시 그리기 끔
            if self.robot is not None:                # .robot: J4는 가짜 축(0)
                self.robot.setJoints([q.get("shoulder_pan", 0.0), q.get("shoulder_lift", 0.0),
                                      q.get("elbow_flex", 0.0), 0.0, q.get("wrist_flex", 0.0),
                                      q.get("wrist_roll", 0.0)])
            try:
                if items:
                    RDK.setPoses(items, poses)        # 한 번의 호출로 전부
            except Exception:  # noqa: BLE001        # 옛 API: 하나씩
                for obj, P in zip(items, poses):
                    obj.setPose(P)
            if self.held is not None:
                g_abs = self._base() * _mat(T["gripper_link"])
                self.held.setPoseAbs(g_abs * self.held_off)
            RDK.Render(False)                         # 이번 프레임 한 번 그리기

    def _tcp_abs(self):
        from robodk import robomath
        pos, _ = self.kin.fk([self.q.get(j, 0.0) for j in self.ARM])
        return self._base() * robomath.transl(*(float(v) * 1000 for v in pos))

    def _move_q(self, q_to, grip=None):
        self._path([q_to], grip=grip)

    def _path(self, qs, grip=None, speed_scale=1.0):
        """경유 자세들을 멈추지 않고 이어서 지나간다. 출발·도착에서만 감속.
        (자세마다 멈췄다 출발하면 툭툭 끊겨 보임)"""
        if self.w.stop_event.is_set():
            raise RuntimeError("stop() 요청")
        pts = [{j: self.q.get(j, 0.0) for j in self.ARM}] + [{j: float(q[j]) for j in self.ARM} for q in qs]
        seg = [max(abs(b[j] - a[j]) for j in self.ARM) for a, b in zip(pts, pts[1:])]
        g0 = self.grip
        g1 = g0 if grip is None else float(grip)
        total = sum(seg)
        speed = float(self.w.cfg.get("soarm_joint_speed", 60)) * max(0.1, float(self.w.cfg.get("simulation_speed", 2)))
        speed *= speed_scale
        gspeed = speed * 1.5                           # 집게는 조금 빠르게
        dur = max(total / speed, abs(g1 - g0) / gspeed, 0.05)
        cum = [0.0]
        for L in seg:
            cum.append(cum[-1] + L)
        fps = float(self.w.cfg.get("soarm_fps", 30))
        t0 = time.monotonic()
        try:
            while True:
                if self.w.stop_event.is_set():
                    raise RuntimeError("stop() 요청")
                u = min(1.0, (time.monotonic() - t0) / dur)
                e = u * u * (3 - 2 * u)                # 전체 경로에서 한 번만 가감속
                if total > 1e-9:
                    d = e * total
                    i = 0
                    while i < len(seg) - 1 and d > cum[i + 1]:
                        i += 1
                    f = 0.0 if seg[i] < 1e-9 else (d - cum[i]) / seg[i]
                    a_, b_ = pts[i], pts[i + 1]
                    self.q = {j: a_[j] + (b_[j] - a_[j]) * f for j in self.ARM}
                self.grip = g0 + (g1 - g0) * e
                self._render()
                if u >= 1.0:
                    break
                time.sleep(max(0.0, 1.0 / fps - 0.002))
            if total > 1e-9:
                self.q = dict(pts[-1])
        finally:
            with self.w.lock:
                self.w.RDK.Render(True)               # 다른 로봇(Dobot)을 위해 자동 그리기 다시 켬

    def _above_dz(self, frame, base_dz):
        """접근 높이(base_dz 위로 얼마나): soarm_lift_mm부터 닿는 높이까지 낮춰 가며."""
        lift = float(self.w.cfg.get("soarm_lift_mm", 40))
        last = None
        for dz in (lift, lift * 0.6, lift * 0.35, 10.0):
            try:
                self._ik_to_frame(frame, base_dz + dz)
                return dz
            except RuntimeError as e:
                last = e
        raise last

    def _above(self, frame, half):
        return self._ik_to_frame(frame, half + self._above_dz(frame, half))

    def _line(self, frame, dz_from, dz_to, step_mm=4.0):
        """손끝을 수직 직선으로 (관절 보간이면 손끝이 휘어서 비스듬히 내려감)."""
        n = max(1, int(abs(dz_to - dz_from) / step_mm))
        out, ref = [], dict(self.q)
        for k in range(1, n + 1):
            q = self._ik_to_frame(frame, dz_from + (dz_to - dz_from) * k / n, q_ref=ref)
            out.append(q)
            ref = q
        return out

    def _ik_to_frame(self, frame, dz_mm, q_ref=None):
        """프레임 위치(물건 바닥 중심) + dz 위에 손끝, 손가락 수직 아래."""
        from robodk import robomath
        rel = robomath.invH(self._base()) * frame.PoseAbs()
        x, y, z = (v / 1000.0 for v in rel.Pos())
        ref = q_ref if q_ref is not None else {j: self.q.get(j, 0.0) for j in self.ARM}
        r = self.kin.ik_topdown(x, y, z + dz_mm / 1000.0, limits=self.urdf.limits, q_ref=ref)
        if not r.ok:
            raise RuntimeError(f"SO-101이 '{frame.Name()}' 위 {dz_mm:.0f}mm에 닿지 않음: {r.problems} "
                               f"(프레임을 팔 회전축에서 약 26cm 안으로)")
        return r.q

    def _home_q(self):
        if self.w.cfg.get("so101_home_deg"):
            return {j: float(self.w.cfg["so101_home_deg"].get(j, 0.0)) for j in self.ARM}
        x, y, z = (v / 1000.0 for v in self.w.cfg.get("so101_home_xyz_mm", [180, 0, 60]))
        r = self.kin.ik_topdown(x, y, z, limits=self.urdf.limits)
        if not r.ok:
            raise RuntimeError(f"SO-101 홈 위치 IK 실패: {r.problems} (robodk.so101_home_xyz_mm 조정)")
        return r.q

    # ---------------------------------------------------------------- 동작
    @guarded("soarm_error")
    def home(self):
        self._move_q(self._home_q())
        return ok("홈")

    @guarded("soarm_error")
    def pick_from_slot(self, slot, medication_id=None):
        """슬롯 위로 가면서 그대로 수직으로 내려감(한 동작) → 집게 닫기 → 수직으로 올라옴."""
        from robodk import robomath
        f = self.w.frame(f"Slot_{slot}")
        half = self.w.pill_size / 2
        up = self._above_dz(f, half)
        above = self._ik_to_frame(f, half + up)
        slow = float(self.w.cfg.get("soarm_approach_scale", 0.5))
        self._path([above], grip=float(self.w.cfg.get("so101_grip_open_deg", 35)))
        self._path(self._line(f, half + up, half), speed_scale=slow)
        pill = self.w.pill_near(self._tcp_abs(), radius=float(self.w.cfg.get("grasp_radius_mm", 30)))
        if pill is None:
            self._path(self._line(f, half, half + up))
            return fail("soarm_grasp_failed", f"슬롯 {slot}에서 빈손 (시뮬레이션: 손끝 근처에 약 없음)")
        self._path([], grip=float(self.w.cfg.get("so101_grip_closed_deg", 8)))
        T = self.urdf.links({**self.q, "gripper": self.grip})
        g_abs = self._base() * _mat(T["gripper_link"])
        self.held, self.held_off = pill, robomath.invH(g_abs) * pill.PoseAbs()
        self._path(self._line(f, half, half + up), speed_scale=slow)
        if self.w.cfg.get("refill_slots", True):          # 시연용: 같은 슬롯에서 여러 개 집을 수 있게 다시 채움
            self.w.spawn(pill.Name().split("#")[0], f)
        return ok(f"{slot}에서 집음 ({pill.Name()})")

    @guarded("soarm_error")
    def place_on_conveyor(self):
        """홈을 지나 컨베이어 위로(멈추지 않고) → 수직으로 내려 놓기 → 집게 열기 → 수직으로 올라와 홈."""
        if self.held is None:
            return fail("soarm_error", "손에 약 없음")
        f = self.w.frame(self.w.name("conveyor_start", "Conveyor_start"))
        half = self.w.pill_size / 2
        drop = half + 3
        up = self._above_dz(f, drop)
        slow = float(self.w.cfg.get("soarm_approach_scale", 0.5))
        self._path([self._home_q(), self._ik_to_frame(f, drop + up)])
        self._path(self._line(f, drop + up, drop), speed_scale=slow)
        pill, self.held = self.held, None
        self.w.detach_to(pill, f)
        self._path([], grip=float(self.w.cfg.get("so101_grip_open_deg", 35)))
        self._path(self._line(f, drop, drop + up), speed_scale=slow)
        self._path([self._home_q()])
        return ok("컨베이어 시작점에 놓고 홈")

    def stop(self):
        self.w.stop_event.set()


# ---------------------------------------------------------------------- 컨베이어
class SimConveyor(ConveyorAdapter):
    """시작점의 약을 끝단까지 미끄러뜨리는 애니메이션 (컨베이어 메커니즘이 있으면 같이 움직임)."""

    def __init__(self, cfg):
        self.w = world(cfg)
        self._state = "unknown"

    @guarded("conveyor_error")
    def connect(self):
        self.w.connect()
        self.start = self.w.frame(self.w.name("conveyor_start", "Conveyor_start"))
        self.end = self.w.frame(self.w.name("conveyor_end", "Conveyor_end"))
        self._state = "ok"
        return ok("RoboDK 컨베이어")

    @guarded("conveyor_error")
    def run_to_end(self, timeout_s):
        from robodk import robomath
        pill = self.w.pill_near(self.start.PoseAbs(), radius=40)
        end_busy = self.w.pill_near(self.end.PoseAbs(), radius=40)
        if end_busy is not None:
            return fail("conveyor_error", "돌리기 전에 이미 끝단에 무언가 있음")
        run_s = float(self.w.cfg.get("conveyor_run_s", 4.0))
        if pill is None:                      # 실제처럼: 아무것도 안 도착 → timeout
            time.sleep(min(timeout_s, run_s))
            return fail("conveyor_timeout", "끝단 도착 없음 (시작점에 약 없음)")
        a, b = pill.PoseAbs(), self.end.PoseAbs()
        pa, pb = a.Pos(), b.Pos()
        steps = max(10, int(run_s * 20))
        for k in range(1, steps + 1):
            if self.w.stop_event.is_set():
                return fail("conveyor_error", "stop() 요청")
            f = k / steps
            d = [(pb[i] - pa[i]) * f for i in range(3)]
            with self.w.lock:
                pill.setPoseAbs(robomath.transl(*d) * a)      # 방향은 그대로, 위치만 이동
            time.sleep(run_s / steps / max(0.1, float(self.w.cfg.get("simulation_speed", 2))))
        with self.w.lock:
            pill.setPoseAbs(b)
        return ok("끝단 도착", seconds=run_s, by="sim")

    def stop(self):
        self.w.stop_event.set()


# ---------------------------------------------------------------------- 카메라 (D435i 대신 위치로 판정)
class SimVision(VisionAdapter):
    def __init__(self, cfg):
        self.w = world(cfg)
        self._state = "unknown"

    @guarded("camera_error")
    def connect(self):
        self.w.connect()
        self.end = self.w.frame(self.w.name("conveyor_end", "Conveyor_end"))
        self._state = "ok"
        return ok("RoboDK 카메라(위치 판정)")

    def _at_end(self):
        return self.w.pill_near(self.end.PoseAbs(), radius=float(self.w.cfg.get("end_radius_mm", 40)))

    def check_end(self):
        pill = self._at_end()
        if pill is None:
            return {"present": False, "medication_id": None, "confidence": 0.0}
        return {"present": True, "medication_id": pill.Name().split("#")[0], "confidence": 1.0}

    def is_present(self):
        return self._at_end() is not None


# ---------------------------------------------------------------------- Dobot
def pose_xyz_yaw(x, y, z=0.0, yaw_deg=0.0):
    from robodk import robomath
    return robomath.transl(float(x), float(y), float(z)) * robomath.rotz(math.radians(float(yaw_deg)))


def dobot_home_joints(w, robot):
    t = w.target("DB_home", required=False)
    if t is not None:
        return t.Joints()
    return robot.JointsHome()


def dobot_down_pose(w, robot, point_abs, dz_mm=0.0):
    """point_abs 위 dz_mm에 도구 끝. 방향은 DB_home에서의 도구 방향을 그 점 쪽으로 돌린 것
    (4축 Dobot은 도구가 항상 아래를 보니까 라이브러리 모델의 축 방향을 몰라도 맞음). 로봇 베이스(=부모 프레임) 기준."""
    from robodk import robomath
    p = robomath.invH(robot.Parent().PoseAbs()) * point_abs * robomath.transl(0, 0, float(dz_mm))
    px, py, pz = p.Pos()
    H = robot.SolveFK(dobot_home_joints(w, robot), robot.PoseTool())
    hx, hy, _ = H.Pos()
    R = robomath.Mat(H)
    R.setPos([0, 0, 0])
    yaw = math.atan2(py, px) - math.atan2(hy, hx)
    return robomath.transl(px, py, pz) * robomath.rotz(yaw) * R


def dobot_reachable(w, robot, pose):
    """pose(로봇 베이스 기준 도구 끝)에 닿는지 RoboDK IK로 확인."""
    j = robot.SolveIK(pose, dobot_home_joints(w, robot), robot.PoseTool())
    v = j.list() if hasattr(j, "list") else list(j)
    n = len(robot.JointsHome().list()) if hasattr(robot.JointsHome(), "list") else 4
    return len(v) >= min(n, 4) and all(abs(x) < 1e4 for x in v)


class SimDobot(DobotAdapter):
    def __init__(self, cfg):
        self.w = world(cfg)
        self.robot = None
        self.held = None
        self.basket_count = 0
        self._state = "unknown"

    @guarded("dobot_error")
    def connect(self):
        self.w.connect()
        self.robot = self.w.robot("dobot", "Dobot")
        self.robot.setSpeed(float(self.w.cfg.get("dobot_speed_mm_s", 100)), -1)
        self.held = None
        self.basket_count = 0
        self._state = "ok"
        return ok(f"RoboDK {self.robot.Name()}")

    def _pose_target(self, frame_key, default_frame, above, override):
        """관절 타깃(override)이 있으면 그것, 없으면 프레임 위치에 흡착컵 끝 (자세는 DB_home 자세를 그쪽으로 돌린 것)."""
        t = self.w.target(override, required=False)
        if t is not None:
            return t
        f = self.w.frame(self.w.name(frame_key, default_frame))
        lift = float(self.w.cfg.get("dobot_lift_mm", 50)) if above else 0.0
        top = self.w.pill_size if frame_key == "conveyor_end" else 0.0
        return dobot_down_pose(self.w, self.robot, f.PoseAbs(), top + lift)

    @guarded("dobot_error")
    def home(self):
        self.w.move(self.robot, self.w.target("DB_home", required=True))
        return ok("홈")

    @guarded("dobot_error")
    def pick_from_conveyor_end(self, offset_mm=(0.0, 0.0)):
        self.w.move(self.robot, self._pose_target("conveyor_end", "Conveyor_end", True, "DB_conv_above"))
        self.w.move(self.robot, self._pose_target("conveyor_end", "Conveyor_end", False, "DB_conv"), linear=True)
        pill = self.w.pill_near(self.w.tcp_abs(self.robot), radius=float(self.w.cfg.get("grasp_radius_mm", 30)))
        if pill is None:
            self.w.move(self.robot, self._pose_target("conveyor_end", "Conveyor_end", True, "DB_conv_above"), linear=True)
            return fail("dobot_grasp_failed", "흡착컵 아래에 약 없음 (시뮬레이션)")
        self.w.attach(pill, self.robot)
        self.held = pill
        self.w.move(self.robot, self._pose_target("conveyor_end", "Conveyor_end", True, "DB_conv_above"), linear=True)
        return ok(f"끝단에서 흡착 ({pill.Name()})")

    @guarded("dobot_error")
    def place_into_robot_basket(self):
        if self.held is None:
            return fail("dobot_error", "손에 약 없음")
        self.w.move(self.robot, self._pose_target("basket", "Basket", True, "DB_basket_above"))
        self.w.move(self.robot, self._pose_target("basket", "Basket", False, "DB_basket"), linear=True)
        self.w.detach_to(self.held, self.w.frame(self.w.name("basket", "Basket")), stack=self.basket_count)
        self.basket_count += 1
        self.held = None
        self.w.move(self.robot, self._pose_target("basket", "Basket", True, "DB_basket_above"), linear=True)
        self.w.move(self.robot, self.w.target("DB_home", required=True))
        return ok("바구니에 놓고 홈")

    def stop(self):
        self.w.stop_robot("dobot", "Dobot")
