# -*- coding: utf-8 -*-
"""
홈케어 로봇 RoboDK 시연 4종 (Physical AI 기반 긴급상황 탐지 시스템)

어르신은 평소 침실 침대에 누워 있다고 가정한다. 터틀봇 위에는 트레이 대신
롤러 상판 적재대(약 컵 포함)를 얹어, 작은 약부터 무거운 상자까지 실어 나른다.

  1) med    : 약을 침대의 어르신께   SO-ARM → 컨베이어 → D435i 확인 → Dobot이 적재대 약 컵에 → 침대 옆 전달
  2) shelf  : 선반 물건을 침대로     리프트 데크가 맨 위 칸 상자를 받아 내려옴 → 롤러로 적재대에 → 침대 옆 전달
  3) night  : 야간 화장실 동행       mmWave 움직임 감지 → HOME 출동 → 앞길 비추며 화장실까지
  4) fall   : 낙상 감지와 신고       침대에서 내려오다 낙상 → mmWave 좌표 → 0.7m 접근·자세 확인 → 응급 신고·영상·사진

사용법 (RoboDK가 켜져 있어야 함)
  python homecare_sim.py build     # 집·장비 배치 생성 + 시연 프로그램 4개 등록 + .rdk 저장
  python homecare_sim.py med | shelf | night | fall | all
  python homecare_sim.py reset     # 처음 상태로
  python homecare_sim.py check     # 도달 거리 검증표만 출력(RoboDK 없이도 됨)

좌표는 mm, 바닥 z=0, 집 크기 7m x 5m (실제 크기).
SO-ARM 모델은 RoboDK 라이브러리에 없어서 두 팔 모두 이 스크립트가 직접 모델링하고
역기구학(평면 2링크 + 수직 공구)으로 움직인다. 링크 길이는 실제 SO-101 / Dobot Magician 근삿값.
"""
import math
import os
import struct
import sys
import time

from robodk.robolink import Robolink, ITEM_TYPE_OBJECT, ITEM_TYPE_STATION
from robodk.robomath import transl, rotx, roty, rotz

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MESH_DIR = os.path.join(HERE, "_meshes")
STATION_NAME = "HomeCare_Demo"
STATION_FILE = os.path.join(HERE, "HomeCare_Demo.rdk")

PERSON_FRONT_YAW = math.pi / 2  # 마네킹 STL의 정면이 -y라고 가정. 뒷걸음질하면 -math.pi / 2 로
LIE_FLIP = 0.0                  # 누운 사람이 엎드려 보이면 math.pi 로 (등을 대고 눕게)

# ---- 영상 속도 조절 ----
SPEED = 1.0        # 2.0이면 두 배 빠름
FRAME_DT = 0.03    # 프레임 사이 대기(초)
LIGHT_LENS = (600, 400, 220)   # 야간 조명 길이 3단(mm). 15° 숙여 600이면 약 0.6m 앞 바닥에서 끝남
LIGHT_LEN = LIGHT_LENS[0]    # 야간 조명 길이(mm). 15° 숙여 약 0.6m 앞 바닥에서 끝남(낮은 벽을 넘지 않게)

DEG = math.pi / 180.0

# ======================================================================
# 배치 (mm)
# ======================================================================
HOUSE_W, HOUSE_D = 7000, 5000
WALL_H, WALL_T = 900, 80            # 위에서 내려다보기 좋게 벽은 낮게

PLAT = dict(x0=300, x1=1420, y0=4300, y1=4900, h=350)   # 약품 스테이션(수납장 위)
PZ = PLAT["h"]
STORAGE_XY = (540, 4580)            # 약 보관함
SOARM_BASE = (700, 4500, PZ)        # SO-ARM
CONV = dict(x0=760, x1=1410, y=4650, w=120, h=70)        # 컨베이어(수납장 위)
CONV_TOP = PZ + CONV["h"]
CAM_XY = (1370, 4800)               # D435i
DOBOT_PED = 250                     # Dobot 받침대 높이
DOBOT_BASE = (1530, 4420, DOBOT_PED)

HOME = (1550, 4080, -90 * DEG)      # 터틀봇 도킹 자리(적재대 약 컵이 Dobot 쪽)

# 터틀봇 Waffle(직접 모델링, 원점 = 바퀴 축 중심) + 롤러 적재대
TB_X0, TB_X1, TB_HW = -190.0, 90.0, 140.0     # 몸체 앞뒤·반폭
RACK_Z = 250.0                                # 적재대 윗면 높이
RACK = dict(x0=-215.0, x1=115.0, hw=155.0)    # 적재대 크기(로봇 기준)
RACK_CENTER = (-50.0, 0.0)
CUP_LOCAL = (-150.0, 95.0)                    # 약 컵 위치(로봇 기준)
CUP_H = 45.0
PAYLOAD_KG = 30                               # TurtleBot3 Waffle 공식 최대 적재

BED = dict(x0=5800, x1=6800, y0=300, y1=2300, h=450)    # 머리 쪽 = y1
BEDSIDE = (5550, 1950, 0 * DEG)                          # 침대 옆 정차(침대를 바라봄)
HAND_XY = (5930, 1980)                                   # 누운 어르신이 손을 뻗는 자리
RESIDENT_WAKE = (5500, 1300, 180 * DEG)                  # 침대 옆에 일어선 자리

SHELF = dict(x0=2800, x1=3600, y0=3300, y1=3550, h=1800, levels=(400, 800, 1200, 1600))
BOX = (220, 180, 200)                                    # 선반 상자(물·생필품, 약 3kg)
SHELF_ITEM_XY = (3400, 3425)
LIFT = dict(x=3400, y=3150, hx=150, hy=140)              # 선반 앞 리프트 데크(롤러)
SHELF_SPOT = (3400, 2840, 90 * DEG)                      # 리프트 앞 터틀봇 정차(선반을 바라봄)

MMWAVE_XY = (6950, 2650)
BATH_DOOR = (5700, 3600)
FALL_FEET = (5300, 700)              # 낙상: 침대 옆 바닥, 머리가 +y
FALL_VIEWS = [(4600, 1950), (4750, 2550), (4600, 1000)]  # 접근점(약 0.7m) + 추가 촬영 2곳

# 경로(벽·가구를 피하는 경유점)
P_HOME_OUT = [(1550, 3500), (2400, 2800), (3900, 2800), (4000, 3150), (4800, 3150)]
WALLS = [   # 벽(x0, x1, y0, y1)
    (0, HOUSE_W, -WALL_T, 0), (0, HOUSE_W, HOUSE_D, HOUSE_D + WALL_T),
    (-WALL_T, 0, 0, HOUSE_D), (HOUSE_W, HOUSE_W + WALL_T, 0, HOUSE_D),
    (4200 - WALL_T / 2, 4200 + WALL_T / 2, 0, 2700),          # 거실|침실
    (4200, 4400, 2800 - WALL_T / 2, 2800 + WALL_T / 2),        # 침실 위쪽 벽(문 4400~5200)
    (5200, HOUSE_W, 2800 - WALL_T / 2, 2800 + WALL_T / 2),
    (5000 - WALL_T / 2, 5000 + WALL_T / 2, 3600, HOUSE_D),     # 화장실 왼쪽 벽
    (5000, 5300, 3600 - WALL_T / 2, 3600 + WALL_T / 2),        # 화장실 아래 벽(문 5300~6100)
    (6100, HOUSE_W, 3600 - WALL_T / 2, 3600 + WALL_T / 2),
]

P_TO_BED = P_HOME_OUT + [(4800, 2450), (BEDSIDE[0], BEDSIDE[1])]

PILL = 32

# 색
C_FLOOR = [0.93, 0.91, 0.86, 1]
C_WALL = [0.80, 0.84, 0.82, 1]
C_WOOD = [0.62, 0.47, 0.33, 1]
C_SOFA = [0.33, 0.47, 0.60, 1]
C_BED = [0.86, 0.86, 0.92, 1]
C_PLAT = [0.70, 0.72, 0.74, 1]
C_PILL = [0.91, 0.33, 0.25, 1]
C_BOXC = [0.82, 0.62, 0.30, 1]
C_SOARM = [0.98, 0.80, 0.20, 1]
C_SOARM2 = [0.95, 0.95, 0.95, 1]
C_DOBOT = [0.95, 0.95, 0.95, 1]
C_DOBOT2 = [0.18, 0.20, 0.22, 1]
C_BELT = [0.15, 0.15, 0.16, 1]
C_TB = [0.28, 0.29, 0.31, 1]
C_RACK = [0.62, 0.66, 0.70, 1]
C_ROLLER = [0.85, 0.86, 0.88, 1]
C_CAM_IDLE = [0.25, 0.25, 0.28, 1]
C_CAM_OK = [0.20, 0.80, 0.35, 1]
C_SENSOR_IDLE = [0.30, 0.55, 0.85, 1]
C_SENSOR_HIT = [1.00, 0.35, 0.20, 1]
C_LIGHT = [1.00, 0.92, 0.45, 0.35]
C_VIEW = [0.30, 0.65, 1.00, 0.30]
C_FLASH = [1.00, 1.00, 1.00, 0.70]
C_BEACON_OFF = [0.35, 0.35, 0.38, 1]
C_BEACON_ON = [1.00, 0.10, 0.10, 1]
C_NIGHT_FLOOR = [0.18, 0.19, 0.25, 1]
C_NIGHT_WALL = [0.25, 0.27, 0.33, 1]
C_PERSON = [0.58, 0.68, 0.82, 1]   # 잠옷(헐렁한 상하의)
C_SKIN = [0.93, 0.79, 0.68, 1]
C_HAIR = [0.30, 0.30, 0.33, 1]     # 머리카락·실내화
P_HALF_D = 125                     # 사람 앞뒤 반두께(mm). 누울 때 등이 바닥·매트리스에 닿게
C_ALERT = [1.00, 0.20, 0.15, 0.45]


# ======================================================================
# STL 생성 (외부 라이브러리 없이)
# ======================================================================
def _norm(a, b, c):
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    l = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
    return (nx / l, ny / l, nz / l)


def write_stl(path, tris):
    with open(path, "wb") as f:
        f.write(b"homecare_sim".ljust(80, b" "))
        f.write(struct.pack("<I", len(tris)))
        for a, b, c in tris:
            f.write(struct.pack("<3f", *_norm(a, b, c)))
            for p in (a, b, c):
                f.write(struct.pack("<3f", *p))
            f.write(b"\0\0")


def box_tris(x0, x1, y0, y1, z0, z1):
    p = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
         (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    faces = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
             (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    return [(p[a], p[b], p[c]) for a, b, c in faces]


def cyl_tris(r, z0, z1, n=28, cx=0.0, cy=0.0):
    t = []
    for i in range(n):
        a0, a1 = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n
        p0 = (cx + r * math.cos(a0), cy + r * math.sin(a0))
        p1 = (cx + r * math.cos(a1), cy + r * math.sin(a1))
        t.append(((cx, cy, z1), (p0[0], p0[1], z1), (p1[0], p1[1], z1)))
        t.append(((cx, cy, z0), (p1[0], p1[1], z0), (p0[0], p0[1], z0)))
        t.append(((p0[0], p0[1], z0), (p1[0], p1[1], z0), (p1[0], p1[1], z1)))
        t.append(((p0[0], p0[1], z0), (p1[0], p1[1], z1), (p0[0], p0[1], z1)))
    return t


def link_tris(length, w, h):
    """+x 방향으로 0..length 뻗은 링크(끝이 둥근 막대 느낌의 상자 + 관절 원통)."""
    t = box_tris(0, length, -w / 2, w / 2, -h / 2, h / 2)
    # 관절 원통(y축 방향) 두 개
    for cx in (0, length):
        for tri in cyl_tris(h * 0.62, -w / 2 - 4, w / 2 + 4, 20):
            # z축 원통을 y축 원통으로: (x, y, z) -> (x + cx, z, y)
            t.append(tuple((p[0] + cx, p[2], p[1]) for p in tri))
    return t


def cone_x_tris(length, r_end, n=28):
    """원점(꼭짓점)에서 +x로 퍼지는 원뿔(조명)."""
    t = []
    for i in range(n):
        a0, a1 = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n
        p0 = (length, r_end * math.cos(a0), r_end * math.sin(a0) * 0.45)
        p1 = (length, r_end * math.cos(a1), r_end * math.sin(a1) * 0.45)
        t.append(((0, 0, 0), p1, p0))
        t.append(((length, 0, 0), p0, p1))
    return t


# ======================================================================
# RoboDK 도우미
# ======================================================================
class Scene:
    def __init__(self, RDK):
        self.RDK = RDK
        self.station = RDK.ActiveStation()

    def add(self, name, tris, color, pose=None):
        os.makedirs(MESH_DIR, exist_ok=True)
        path = os.path.join(MESH_DIR, name + ".stl")
        write_stl(path, tris)
        return self.add_file(name, path, color, pose)

    def add_file(self, name, path, color, pose=None):
        it = self.RDK.AddFile(path, self.station)
        if not it.Valid():
            raise RuntimeError("파일을 불러오지 못했습니다: " + path)
        it.setName(name)
        if color is not None:
            it.setColor(color)
        if pose is not None:
            it.setPose(pose)
        return it


def get(RDK, name):
    it = RDK.Item(name, ITEM_TYPE_OBJECT)
    if not it.Valid():
        raise RuntimeError("'%s' 항목이 없습니다. 먼저 'python homecare_sim.py build'를 실행하세요." % name)
    return it


def say(RDK, msg):
    print(msg)
    try:
        RDK.ShowMessage(msg, False)
    except Exception:
        pass


def frame(RDK):
    RDK.Render()
    time.sleep(FRAME_DT)


def wait(RDK, sec):
    for _ in range(max(1, int(sec / SPEED / FRAME_DT))):
        frame(RDK)


def steps_for(dist_mm, mm_per_step):
    return max(2, int(abs(dist_mm) / (mm_per_step * SPEED)))


def ang_wrap(a):
    while a > math.pi:
        a -= 2 * math.pi
    while a < -math.pi:
        a += 2 * math.pi
    return a


def ease(u):
    return 0.5 - 0.5 * math.cos(math.pi * u)


# ======================================================================
# 팔: 수평 회전 + 평면 2링크 + 수직 공구 (SO-ARM, Dobot 공용)
# ======================================================================
class PlanarArm:
    def __init__(self, RDK, name, base, base_yaw, Hs, L1, L2, tool_len, tool_r, home_tip):
        self.RDK, self.name = RDK, name
        self.base = list(base)         # 기준점(바닥면), 리프트에 달리면 z가 바뀜
        self.base_yaw = base_yaw
        self.Hs, self.L1, self.L2 = Hs, L1, L2
        self.tool_len, self.tool_r = tool_len, tool_r
        self.home_tip_rel = home_tip   # 기준점 기준 (x, y, z)
        self.q = None
        self.carry = None

    # ---- 생성 ----
    def build(self, sc, style):
        if style == "soarm":
            c1, c2 = C_SOARM, C_SOARM2
            sc.add(self.name + "_Base", cyl_tris(55, 0, 40) + box_tris(-60, 60, -50, 50, 0, 12), c2)
            sc.add(self.name + "_Turret", cyl_tris(32, 0, self.Hs - 15) + box_tris(-25, 25, -30, 30, self.Hs - 30, self.Hs + 10), c1)
            sc.add(self.name + "_L1", link_tris(self.L1, 34, 30), c1)
            sc.add(self.name + "_L2", link_tris(self.L2, 30, 26), c1)
            tool = box_tris(-16, 16, -20, 20, -self.tool_len * 0.55, 0)
            tool += box_tris(-6, 6, -20, -12, -self.tool_len, -self.tool_len * 0.5)   # 집게 손가락
            tool += box_tris(-6, 6, 12, 20, -self.tool_len, -self.tool_len * 0.5)
            sc.add(self.name + "_Tool", tool, c2)
        else:  # dobot
            c1, c2 = C_DOBOT, C_DOBOT2
            sc.add(self.name + "_Base", box_tris(-80, 80, -80, 80, 0, 60), c2)
            sc.add(self.name + "_Turret", cyl_tris(70, 0, 30) + box_tris(-35, 35, -45, 45, 30, self.Hs + 15), c1)
            sc.add(self.name + "_L1", link_tris(self.L1, 30, 30), c1)
            sc.add(self.name + "_L2", link_tris(self.L2, 26, 26), c1)
            tool = box_tris(0, self.tool_r, -14, 14, -12, 12)                      # 앞 브래킷
            tool += cyl_tris(14, -self.tool_len + 22, 0, 20, cx=self.tool_r)      # 흡착 노즐
            tool += cyl_tris(9, -self.tool_len, -self.tool_len + 22, 20, cx=self.tool_r)  # 석션컵
            sc.add(self.name + "_Tool", tool, c2)

    def attach(self):
        g = lambda s: get(self.RDK, self.name + s)
        self.o_base, self.o_turret, self.o_l1, self.o_l2, self.o_tool = (
            g("_Base"), g("_Turret"), g("_L1"), g("_L2"), g("_Tool"))
        return self

    # ---- 기구학 ----
    def ik(self, p, quiet=True):
        """p: 공구 끝(집는 점) 월드 좌표. 반환 (q, 여유mm). 닿지 않으면 가장 가까운 자세."""
        bx, by, bz = self.base
        dx, dy = p[0] - bx, p[1] - by
        yaw_w = math.atan2(dy, dx)
        r = math.hypot(dx, dy) - self.tool_r
        zw = (p[2] + self.tool_len) - (bz + self.Hs)
        D = math.hypot(r, zw)
        reach = self.L1 + self.L2
        margin = reach - D
        D2 = min(max(D, abs(self.L1 - self.L2) + 1.0), reach - 0.5)
        if D2 != D and D > 1e-6:
            r, zw = r * D2 / D, zw * D2 / D
        c = (self.L1 ** 2 + D2 ** 2 - self.L2 ** 2) / (2 * self.L1 * D2)
        a1 = math.atan2(zw, r) + math.acos(max(-1.0, min(1.0, c)))
        ex, ez = self.L1 * math.cos(a1), self.L1 * math.sin(a1)
        a2 = math.atan2(zw - ez, r - ex)
        if not quiet and margin < 0:
            print("  [경고] %s: 목표까지 %.0fmm 모자람" % (self.name, -margin))
        return (ang_wrap(yaw_w - self.base_yaw), a1, a2), margin

    def tip(self, q):
        yaw_w = self.base_yaw + q[0]
        bx, by, bz = self.base
        r = self.L1 * math.cos(q[1]) + self.L2 * math.cos(q[2]) + self.tool_r
        z = bz + self.Hs + self.L1 * math.sin(q[1]) + self.L2 * math.sin(q[2]) - self.tool_len
        return (bx + r * math.cos(yaw_w), by + r * math.sin(yaw_w), z)

    def draw(self, q):
        self.q = q
        bx, by, bz = self.base
        yaw_w = self.base_yaw + q[0]
        S = (0.0, bz + self.Hs)
        E = (S[0] + self.L1 * math.cos(q[1]), S[1] + self.L1 * math.sin(q[1]))
        W = (E[0] + self.L2 * math.cos(q[2]), E[1] + self.L2 * math.sin(q[2]))
        Rz = rotz(yaw_w)

        def w(rr, zz):
            return transl(bx, by, 0) * Rz * transl(rr, 0, zz)

        self.o_base.setPoseAbs(transl(bx, by, bz) * rotz(self.base_yaw))
        self.o_turret.setPoseAbs(transl(bx, by, bz) * Rz)
        self.o_l1.setPoseAbs(w(*S) * roty(-q[1]))
        self.o_l2.setPoseAbs(w(*E) * roty(-q[2]))
        self.o_tool.setPoseAbs(w(*W))
        if self.carry is not None:
            t = self.tip(q)
            self.carry.setPoseAbs(transl(*t) * rotz(yaw_w))

    def home_q(self):
        hx, hy, hz = self.home_tip_rel
        c, s = math.cos(self.base_yaw), math.sin(self.base_yaw)
        p = (self.base[0] + c * hx - s * hy, self.base[1] + s * hx + c * hy, self.base[2] + hz)
        return self.ik(p)[0]

    def move_q(self, q2, sec):
        q1 = self.q if self.q is not None else q2
        n = max(2, int(sec / (FRAME_DT * 1.6) / SPEED))
        dyaw = ang_wrap(q2[0] - q1[0])
        for i in range(1, n + 1):
            u = ease(i / n)
            self.draw((q1[0] + dyaw * u, q1[1] + (q2[1] - q1[1]) * u, q1[2] + (q2[2] - q1[2]) * u))
            frame(self.RDK)

    def move(self, p, sec=1.2):
        q, _ = self.ik(p, quiet=False)
        self.move_q(q, sec)

    def go_home(self, sec=1.2):
        self.move_q(self.home_q(), sec)

    def above(self, p, lift):
        """p 위로 lift만큼 올린 점. 팔이 닿지 않으면 닿는 높이까지 줄인다."""
        for k in range(10):
            q = (p[0], p[1], p[2] + lift * (1 - k / 10.0))
            if self.ik(q)[1] >= 0:
                return q
        return (p[0], p[1], p[2] + 10)

    def pick(self, item, top, lift=90, sec=1.0):
        """item 윗면 중앙 top(x,y,z)으로 내려가 집고 들어 올린다."""
        up = self.above(top, lift)
        self.move(up, sec * 1.3)
        self.move(top, sec)
        item.setParentStatic(self.RDK.ActiveStation())
        self.carry = item
        wait(self.RDK, 0.3)
        self.move(up, sec)

    def place(self, top, lift=90, sec=1.0, parent=None):
        up = self.above(top, lift)
        self.move(up, sec * 1.4)
        self.move(top, sec)
        it, self.carry = self.carry, None
        if parent is not None:
            it.setParentStatic(parent)
        wait(self.RDK, 0.3)
        self.move(up, sec)
        return it


def cyl_axis_tris(r, a0, a1, c1, c2, axis, n=20):
    """axis 방향 원통. axis='x'면 (y,z)=(c1,c2)를 지나는 x축 원통, 'y'면 (x,z)=(c1,c2)를 지나는 y축 원통."""
    out = []
    for tri in cyl_tris(r, a0, a1, n, cx=c1, cy=c2):
        if axis == "y":   # (X,Y,Z) -> (X, Z, Y)
            pts = [(p[0], p[2], p[1]) for p in tri]
        else:             # (X,Y,Z) -> (Z, X, Y)
            pts = [(p[2], p[0], p[1]) for p in tri]
        out.append((pts[0], pts[2], pts[1]) if axis == "y" else tuple(pts))
    return out


def make_soarm(RDK):
    # SO-101 근삿값: 어깨 높이 115, 상완 116, 전완 135, 손목~집게 끝 105
    return PlanarArm(RDK, "SO-ARM", SOARM_BASE, 90 * DEG, 115, 116, 135, 105, 0.0, (150, 0, 190))


def make_dobot(RDK):
    # Dobot Magician 근삿값: 어깨 높이 138, 뒷팔 135, 앞팔 147, 석션컵 앞 60·아래 75
    return PlanarArm(RDK, "Dobot", DOBOT_BASE, -90 * DEG, 138, 135, 147, 75, 60.0, (170, 0, 130))


def local_to_world(pose_xyyaw, lx, ly):
    x, y, yaw = pose_xyyaw
    c, s = math.cos(yaw), math.sin(yaw)
    return (x + c * lx - s * ly, y + s * lx + c * ly)


# ======================================================================
# 터틀봇 (Waffle + 롤러 적재대)
# ======================================================================
def turtle_tris():
    t = []
    for z in (12, 60, 108):                                    # 와플 판 3단
        t += box_tris(TB_X0, TB_X1, -TB_HW, TB_HW, z, z + 8)
    for x in (TB_X0 + 15, TB_X1 - 15):                         # 기둥
        for y in (-TB_HW + 15, TB_HW - 15):
            t += box_tris(x - 6, x + 6, y - 6, y + 6, 12, 116)
    t += box_tris(TB_X0 + 25, TB_X1 - 25, -TB_HW + 25, TB_HW - 25, 20, 100)   # 배터리·보드
    for y in (-TB_HW - 24, TB_HW):                             # 바퀴
        t += cyl_axis_tris(33, y, y + 24, 0, 33, "y")
    t += cyl_tris(12, 0, 20, cx=TB_X0 + 30)                    # 캐스터
    t += cyl_tris(36, 116, 150, cx=-20)                        # LDS 라이다
    for x in (RACK["x0"] + 25, RACK["x1"] - 25):               # 적재대 기둥
        for y in (-RACK["hw"] + 25, RACK["hw"] - 25):
            t += box_tris(x - 7, x + 7, y - 7, y + 7, 116, RACK_Z - 22)
    t += box_tris(-20, 20, -60, 60, 116, 130)                  # 카메라 마운트(앞)
    t += box_tris(TB_X1 - 20, TB_X1, -30, 30, 130, 170)        # Pi 카메라
    return t


def rack_tris():
    """롤러 상판 적재대: 바닥판 + 좌우 난간 + 롤러(앞뒤로 굴러감) + 약 컵."""
    x0, x1, hw = RACK["x0"], RACK["x1"], RACK["hw"]
    t = box_tris(x0, x1, -hw, hw, RACK_Z - 22, RACK_Z - 14)
    for y in (-hw, hw - 12):
        t += box_tris(x0, x1, y, y + 12, RACK_Z - 22, RACK_Z + 35)
    return t


def rollers_tris(x0, x1, y0, y1, z_top, along):
    """along='x'면 물건이 x로 굴러가도록 y축 롤러를 x 방향으로 늘어놓음."""
    t = []
    r = 8.0
    if along == "x":
        x = x0 + 18
        while x < x1 - 10:
            t += cyl_axis_tris(r, y0 + 14, y1 - 14, x, z_top - r, "y", 12)
            x += 30
    else:
        y = y0 + 18
        while y < y1 - 10:
            t += cyl_axis_tris(r, x0 + 14, x1 - 14, y, z_top - r, "x", 12)
            y += 30
    return t


def cup_tris():
    cx, cy = CUP_LOCAL
    w, th = 40.0, 5.0
    t = box_tris(cx - w, cx + w, cy - w, cy + w, RACK_Z, RACK_Z + th)
    t += box_tris(cx - w, cx + w, cy - w, cy - w + th, RACK_Z, RACK_Z + CUP_H)
    t += box_tris(cx - w, cx + w, cy + w - th, cy + w, RACK_Z, RACK_Z + CUP_H)
    t += box_tris(cx - w, cx - w + th, cy - w, cy + w, RACK_Z, RACK_Z + CUP_H)
    t += box_tris(cx + w - th, cx + w, cy - w, cy + w, RACK_Z, RACK_Z + CUP_H)
    return t


LIGHT_LOCAL = transl(TB_X1 + 10, 0, 160) * roty(15 * DEG)   # 바닥 쪽으로 숙여 발밑을 비춤
LIGHT_NAMES = ("TB3_Light", "TB3_LightM", "TB3_LightS")


def light_obstacles():
    b, s, sh = BED, dict(x0=1000, x1=2600, y0=300, y1=1100), SHELF
    return list(WALLS) + [(b["x0"], b["x1"], b["y0"], b["y1"]), (s["x0"], s["x1"], s["y0"], s["y1"]),
                          (sh["x0"], sh["x1"], sh["y0"], sh["y1"]), (6300, 6700, 4500, 4950)]


def light_fits(x, y, yaw, length):
    """조명 원뿔(길이 length, 끝 반폭 200*length/600)이 벽·가구와 겹치지 않는지."""
    c, s = math.cos(yaw), math.sin(yaw)
    reach = length * math.cos(15 * DEG)
    r_end = 200.0 * length / LIGHT_LENS[0]
    ax, ay = x + c * (TB_X1 + 10), y + s * (TB_X1 + 10)
    for i in range(11):
        u = i / 10.0
        cx, cy = ax + c * reach * u, ay + s * reach * u
        for k in (-1, 0, 1):
            px, py = cx - s * r_end * u * k, cy + c * r_end * u * k
            if not (5 < px < HOUSE_W - 5 and 5 < py < HOUSE_D - 5):
                return False
            for x0, x1, y0, y1 in light_obstacles():
                if x0 - 15 < px < x1 + 15 and y0 - 15 < py < y1 + 15:
                    return False
    return True


class Turtle:
    CHILD_LOCAL = {
        "TB3_Rack": None,                                   # 적재대(로봇 좌표로 만든 형상)
        "TB3_Light": LIGHT_LOCAL,     # 조명 3단(긴 것→짧은 것). 벽·가구 앞에서는 짧은 것으로 바꿈
        "TB3_LightM": LIGHT_LOCAL,
        "TB3_LightS": LIGHT_LOCAL,
        "TB3_View": (transl(TB_X1, 0, 160) * roty(6 * DEG)),
        "TB3_Beacon": None,
        "TB3_Rollers": None,
    }

    def __init__(self, RDK):
        self.RDK = RDK
        self.o = get(RDK, "TurtleBot3")
        self.x, self.y, self.yaw = HOME

    def pose(self):
        return transl(self.x, self.y, 0) * rotz(self.yaw)

    light_on = False
    light_shown = None
    last = HOME

    def set(self, x, y, yaw):
        self.x, self.y, self.yaw = x, y, yaw
        Turtle.last = (x, y, yaw)
        self.o.setPoseAbs(self.pose())
        if Turtle.light_on:
            update_light(self.RDK)

    def attach_children(self):
        st = self.RDK.ActiveStation()
        for name, local in self.CHILD_LOCAL.items():
            it = get(self.RDK, name)
            it.setParentStatic(st)
            it.setPoseAbs(self.pose() * (local if local is not None else transl(0, 0, 0)))
            it.setParentStatic(self.o)

    def world(self, lx, ly, z):
        x, y = local_to_world((self.x, self.y, self.yaw), lx, ly)
        return (x, y, z)

    def rack_center(self, z):
        return self.world(RACK_CENTER[0], RACK_CENTER[1], z)

    def cup(self):
        return self.world(CUP_LOCAL[0], CUP_LOCAL[1], RACK_Z + 5 + PILL)

    def turn_to(self, yaw, deg_per_step=4.0):
        d = ang_wrap(yaw - self.yaw)
        n = max(2, int(abs(d) / (deg_per_step * DEG * SPEED)))
        y0 = self.yaw
        for i in range(1, n + 1):
            self.set(self.x, self.y, y0 + d * ease(i / n))
            frame(self.RDK)

    def face(self, px, py):
        self.turn_to(math.atan2(py - self.y, px - self.x))

    def line_to(self, px, py, mm_per_step=22.0):
        dx, dy = px - self.x, py - self.y
        n = steps_for(math.hypot(dx, dy), mm_per_step)
        x0, y0 = self.x, self.y
        for i in range(1, n + 1):
            self.set(x0 + dx * i / n, y0 + dy * i / n, self.yaw)
            frame(self.RDK)

    def drive(self, pts, final_yaw=None):
        for px, py in pts:
            if math.hypot(px - self.x, py - self.y) < 1:
                continue
            self.face(px, py)
            self.line_to(px, py)
        if final_yaw is not None:
            self.turn_to(final_yaw)

    def back_to(self, px, py):
        """방향은 그대로 두고 후진(도킹)."""
        self.line_to(px, py, 12.0)

    def go_home(self, via):
        self.drive(list(via) + [(HOME[0], 3500)])
        self.turn_to(HOME[2])
        self.back_to(HOME[0], HOME[1])


# ======================================================================
# 사람
# ======================================================================
def ring_tris(r0, z0, r1, z1, n=24, cx=0.0, cy=0.0):
    """옆면만 있는 원뿔대(반지름 r0@z0 → r1@z1)."""
    t = []
    for i in range(n):
        a0, a1 = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n
        p00 = (cx + r0 * math.cos(a0), cy + r0 * math.sin(a0), z0)
        p01 = (cx + r0 * math.cos(a1), cy + r0 * math.sin(a1), z0)
        p10 = (cx + r1 * math.cos(a0), cy + r1 * math.sin(a0), z1)
        p11 = (cx + r1 * math.cos(a1), cy + r1 * math.sin(a1), z1)
        t += [(p00, p01, p11), (p00, p11, p10)]
    return t


def sphere_tris(r, cz, z_from=-1.0, z_to=1.0, n_lat=8, cx=0.0, cy=0.0):
    """구(또는 z_from~z_to 사이 띠, 반지름 비율 -1~1)."""
    t = []
    for k in range(n_lat):
        a0 = -math.pi / 2 + math.pi * k / n_lat
        a1 = -math.pi / 2 + math.pi * (k + 1) / n_lat
        if math.sin(a1) <= z_from or math.sin(a0) >= z_to:
            continue
        t += ring_tris(r * math.cos(a0), cz + r * math.sin(a0), r * math.cos(a1), cz + r * math.sin(a1), cx=cx, cy=cy)
    return t


def person_body_tris():
    t = []
    for sx in (-95, 95):
        t += cyl_tris(80, 70, 830, cx=sx)                       # 바지(헐렁하게)
        t += cyl_tris(58, 870, 1360, cx=sx * 2.76)              # 소매
        t += sphere_tris(58, 1360, 0.0, 1.0, cx=sx * 2.76)       # 어깨 둥글게
    t += box_tris(-210, 210, -125, 125, 800, 1390)              # 상의(곧은 박스형, 엉덩이까지 덮음)
    return t


def person_skin_tris():
    t = []
    for sx in (-262, 262):
        t += cyl_tris(42, 770, 872, cx=sx)                      # 손
    t += cyl_tris(48, 1385, 1450)                               # 목
    t += sphere_tris(105, 1545)                                 # 머리
    return t


def person_hair_tris():
    t = sphere_tris(112, 1550, 0.25, 1.0, cy=12)                # 머리카락(정수리·뒤통수)
    for sx in (-95, 95):
        t += box_tris(sx - 55, sx + 55, -150, 60, 0, 70)        # 실내화(앞이 -y)
    return t


def person_stand(RDK, x, y, heading):
    get(RDK, "Resident").setPoseAbs(transl(x, y, 0) * rotz(heading + PERSON_FRONT_YAW))


def person_lie(RDK, feet_x, feet_y, z_surface):
    # 키 방향(z)을 +y로 눕힘. 등(+y 쪽, P_HALF_D)이 z_surface에 닿게
    get(RDK, "Resident").setPoseAbs(transl(feet_x, feet_y, z_surface + P_HALF_D) * rotx(-90 * DEG) * rotz(LIE_FLIP))


def person_walk(RDK, p0, p1, sec):
    """서 있는 자세로 p0(x, y, heading)에서 p1까지: 가는 방향으로 돌아선 뒤 걷고, 도착해서 p1 방향으로 돌아섬(뒷걸음 없음)."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    hd = math.atan2(dy, dx) if math.hypot(dx, dy) > 1 else p1[2]

    def turn(x, y, h0, h1, t):
        d = ang_wrap(h1 - h0)
        n = max(2, int(t / FRAME_DT / SPEED))
        for i in range(1, n + 1):
            person_stand(RDK, x, y, h0 + d * ease(i / n))
            frame(RDK)

    turn(p0[0], p0[1], p0[2], hd, sec * 0.25)
    n = max(2, int(sec * 0.55 / FRAME_DT / SPEED))
    for i in range(1, n + 1):
        u = ease(i / n)
        person_stand(RDK, p0[0] + dx * u, p0[1] + dy * u, hd)
        frame(RDK)
    turn(p1[0], p1[1], hd, p1[2], sec * 0.2)


def person_fall(RDK, feet_x, feet_y, sec=0.9):
    """발을 축으로 뒤로 넘어져 person_lie(바닥)와 같은 자세로 끝남."""
    it = get(RDK, "Resident")
    n = max(2, int(sec / FRAME_DT / SPEED))
    for i in range(1, n + 1):
        s = (i / n) ** 2          # 점점 빨라지게
        it.setPoseAbs(transl(feet_x, feet_y, P_HALF_D * math.sin(s * math.pi / 2)) * rotx(-90 * DEG * s) * rotz(LIE_FLIP))
        frame(RDK)


def person_get_up(RDK, sec=2.6):
    """침대에서 일어나기: 누운 채 침대 옆 빈 곳으로 옮긴 뒤 → 그 자리에서 발을 축으로 일어섬 → RESIDENT_WAKE로 걸음.
    침대를 뚫지 않게 세 단계로 나눈다."""
    it = get(RDK, "Resident")
    bx, by, bz = (BED["x0"] + BED["x1"]) / 2, BED["y0"] + 250, BED["h"] + P_HALF_D
    sx = BED["x0"] - 350                       # 침대 옆 빈 곳(몸 반폭 약 230mm + 여유)
    n1 = max(2, int(sec * 0.3 / FRAME_DT / SPEED))
    for i in range(1, n1 + 1):                 # 1) 누운 채 침대 옆으로
        u = ease(i / n1)
        it.setPoseAbs(transl(bx + (sx - bx) * u, by, bz) * rotx(-90 * DEG) * rotz(LIE_FLIP))
        frame(RDK)
    n2 = max(2, int(sec * 0.4 / FRAME_DT / SPEED))
    for i in range(1, n2 + 1):                 # 2) 발을 축으로 일어서며 바닥에 내려섬
        u = ease(i / n2)
        it.setPoseAbs(transl(sx, by, bz * (1 - u)) * rotx(-90 * DEG * (1 - u)) * rotz(LIE_FLIP))
        frame(RDK)
    person_walk(RDK, (sx, by, LIE_FLIP - PERSON_FRONT_YAW), RESIDENT_WAKE, 1.4)   # 3) 침대 옆 자리로


def person_in_bed(RDK):
    person_lie(RDK, (BED["x0"] + BED["x1"]) / 2, BED["y0"] + 250, BED["h"])


def slide(RDK, item, p0, p1, sec):
    n = max(2, int(sec / FRAME_DT / SPEED))
    for i in range(1, n + 1):
        u = ease(i / n)
        item.setPoseAbs(transl(p0[0] + (p1[0] - p0[0]) * u, p0[1] + (p1[1] - p0[1]) * u, p0[2] + (p1[2] - p0[2]) * u))
        frame(RDK)


def blink(RDK, item, c_on, c_off, times=4, sec=0.3):
    for i in range(times):
        item.setColor(c_on if i % 2 == 0 else c_off)
        wait(RDK, sec)
    item.setColor(c_on)


# ======================================================================
# 장면 생성
# ======================================================================
def build(RDK):
    if RDK.Item(STATION_NAME, ITEM_TYPE_STATION).Valid():
        print("이미 열린 '%s' 스테이션이 있어 새 탭으로 하나 더 만듭니다. 이전 탭은 닫아도 됩니다." % STATION_NAME)
    RDK.AddStation(STATION_NAME)
    RDK.Render(False)
    sc = Scene(RDK)

    # 바닥·벽
    sc.add("Floor", box_tris(0, HOUSE_W, 0, HOUSE_D, -20, 0), C_FLOOR)
    walls = WALLS
    tris = []
    for x0, x1, y0, y1 in walls:
        tris += box_tris(x0, x1, y0, y1, 0, WALL_H)
    sc.add("Walls", tris, C_WALL)

    # 가구
    s = dict(x0=1000, x1=2600, y0=300, y1=1100, h=420)
    sc.add("Sofa", box_tris(s["x0"], s["x1"], s["y0"], s["y1"], 0, s["h"])
           + box_tris(s["x0"], s["x1"], s["y0"], s["y0"] + 200, s["h"], 800), C_SOFA)
    b = BED
    sc.add("Bed", box_tris(b["x0"], b["x1"], b["y0"], b["y1"], 0, b["h"])
           + box_tris(b["x0"], b["x1"], b["y1"] - 60, b["y1"], b["h"], 900), C_BED)
    sc.add("Pillow", box_tris(b["x0"] + 250, b["x1"] - 250, b["y1"] - 300, b["y1"] - 80, b["h"], b["h"] + 80), [0.97, 0.97, 1.0, 1])
    sc.add("Toilet", box_tris(6300, 6700, 4500, 4950, 0, 420) + box_tris(6300, 6700, 4850, 4950, 420, 800), [0.97, 0.97, 0.97, 1])
    sc.add("BathroomSign", box_tris(6150, 6450, 3600 - WALL_T / 2, 3600 + WALL_T / 2, WALL_H, WALL_H + 15), [0.3, 0.6, 0.9, 1])   # 문 옆 벽 위

    # 선반 + 리프트 데크
    sh = SHELF
    st = []
    for x in (sh["x0"], sh["x1"] - 30):
        st += box_tris(x, x + 30, sh["y0"], sh["y1"], 0, sh["h"])
    for z in (60,) + sh["levels"]:
        st += box_tris(sh["x0"], sh["x1"], sh["y0"], sh["y1"], z - 20, z)
    st += box_tris(sh["x0"] + 30, sh["x1"] - 30, sh["y1"] - 15, sh["y1"], 60, sh["h"])     # 뒤판
    sc.add("Shelf", st, C_WOOD)
    for i, z in enumerate(sh["levels"][:3]):
        sc.add("ShelfDeco%d" % i, box_tris(sh["x0"] + 80, sh["x0"] + 300, sh["y0"] + 30, sh["y1"] - 30, z, z + 150), [0.55, 0.65, 0.55, 1])
    L = LIFT
    rails = []
    for x in (L["x"] - L["hx"] - 35, L["x"] + L["hx"] + 5):
        rails += box_tris(x, x + 30, L["y"] + L["hy"], L["y"] + L["hy"] + 40, 0, sh["h"] + 50)
    rails += box_tris(L["x"] - L["hx"] - 35, L["x"] + L["hx"] + 35, L["y"] + L["hy"], L["y"] + L["hy"] + 40, sh["h"] + 50, sh["h"] + 80)
    sc.add("LiftRails", rails, C_DOBOT2)
    sc.add("LiftDeck", box_tris(-L["hx"], L["hx"], -L["hy"], L["hy"], -26, -16)
           + box_tris(-L["hx"] - 5, -L["hx"] + 5, -L["hy"], L["hy"], -26, 30)
           + box_tris(L["hx"] - 5, L["hx"] + 5, -L["hy"], L["hy"], -26, 30)
           + rollers_tris(-L["hx"], L["hx"], -L["hy"], L["hy"], 0, "y"), C_RACK)
    sc.add("ShelfBox", box_tris(-BOX[0] / 2, BOX[0] / 2, -BOX[1] / 2, BOX[1] / 2, -BOX[2], 0)
           + box_tris(-BOX[0] / 2 + 20, BOX[0] / 2 - 20, -8, 8, 0, 6), C_BOXC)

    # 약품 스테이션
    p = PLAT
    sc.add("MedStation", box_tris(p["x0"], p["x1"], p["y0"], p["y1"], 0, p["h"]), C_PLAT)
    sx, sy = STORAGE_XY
    sc.add("PillStorage", box_tris(sx - 90, sx + 90, sy - 70, sy + 70, PZ, PZ + 60)
           + box_tris(sx - 90, sx + 90, sy + 50, sy + 70, PZ + 60, PZ + 200), [0.40, 0.62, 0.55, 1])
    c = CONV
    sc.add("Conveyor", box_tris(c["x0"], c["x1"], c["y"] - c["w"] / 2 - 15, c["y"] + c["w"] / 2 + 15, PZ, PZ + c["h"] - 8)
           + box_tris(c["x0"] - 10, c["x0"] + 10, c["y"] - 70, c["y"] + 70, PZ, PZ + c["h"] + 15)
           + box_tris(c["x1"] - 10, c["x1"] + 10, c["y"] - 70, c["y"] + 70, PZ, PZ + c["h"] + 15), [0.45, 0.47, 0.50, 1])
    sc.add("ConveyorBelt", box_tris(c["x0"], c["x1"], c["y"] - c["w"] / 2, c["y"] + c["w"] / 2, PZ + c["h"] - 8, CONV_TOP), C_BELT)
    dx_, dy_, dz_ = DOBOT_BASE
    sc.add("DobotPedestal", box_tris(dx_ - 90, dx_ + 90, dy_ - 90, dy_ + 90, 0, dz_), C_PLAT)
    cx, cy = CAM_XY
    sc.add("D435i_Pole", box_tris(cx - 12, cx + 12, cy - 12, cy + 12, PZ, PZ + 420)
           + box_tris(cx - 12, cx + 12, CONV["y"] - 12, cy + 12, PZ + 400, PZ + 420), [0.3, 0.3, 0.3, 1])
    sc.add("D435i", box_tris(cx - 45, cx + 45, CONV["y"] - 14, CONV["y"] + 14, PZ + 365, PZ + 400), C_CAM_IDLE)
    sc.add("Pill", box_tris(-PILL / 2, PILL / 2, -PILL / 2, PILL / 2, -PILL, 0), C_PILL)

    # 팔
    make_soarm(RDK).build(sc, "soarm")
    make_dobot(RDK).build(sc, "dobot")

    # 센서·표시
    mx, my = MMWAVE_XY
    sc.add("mmWave", box_tris(mx - 40, mx + 10, my - 50, my + 50, 1500, 1580)
           + box_tris(mx - 10, mx + 10, my - 10, my + 10, 0, 1500), C_SENSOR_IDLE)
    sc.add("HomeDock", box_tris(HOME[0] - 170, HOME[0] + 170, HOME[1] - 40, HOME[1] + 240, 0, 6), [0.25, 0.70, 0.45, 1])
    fx, fy = FALL_FEET[0], FALL_FEET[1] + 840
    sc.add("FallMarker", cyl_tris(950, 1, 8, 40, cx=fx, cy=fy), C_ALERT)

    # 터틀봇 + 적재대 + 조명·카메라 시야·경광등
    sc.add("TurtleBot3", turtle_tris(), C_TB)
    sc.add("TB3_Rack", rack_tris() + cup_tris(), C_RACK)
    sc.add("TB3_Rollers", rollers_tris(RACK["x0"], RACK["x1"], -RACK["hw"] + 12, RACK["hw"] - 12, RACK_Z, "x"), C_ROLLER)
    for name, L in zip(LIGHT_NAMES, LIGHT_LENS):
        sc.add(name, cone_x_tris(L, 200.0 * L / LIGHT_LENS[0]), C_LIGHT)
    sc.add("TB3_View", cone_x_tris(1100, 520), C_VIEW)
    sc.add("TB3_Beacon", cyl_tris(18, RACK_Z + 35, RACK_Z + 75, cx=RACK["x1"] - 30, cy=RACK["hw"] - 30), C_BEACON_OFF)

    # 어르신
    # 단순한 사람 모형(키 약 1.65m, 정면 -y, 발바닥 원점): 헐렁한 잠옷 상하의 + 머리·손 + 머리카락·실내화.
    # 몸매가 드러나는 마네킹 STL 대신 쓴다. 피부·머리카락은 몸(Resident)에 붙여 함께 움직인다.
    per = sc.add("Resident", person_body_tris(), C_PERSON)
    for name, tris, col in (("Resident_Skin", person_skin_tris(), C_SKIN), ("Resident_Hair", person_hair_tris(), C_HAIR)):
        sc.add(name, tris, col).setParentStatic(per)

    reset(RDK)
    RDK.Render(True)

    # 시연 프로그램 4개를 스테이션에 등록(트리에서 더블클릭으로 실행)
    for f in ("Demo1_Medication.py", "Demo2_HighShelf.py", "Demo3_NightEscort.py", "Demo4_FallAlert.py", "Demo0_Reset.py"):
        path = os.path.join(HERE, f)
        if os.path.exists(path):
            RDK.AddFile(path)
    try:
        RDK.Save(STATION_FILE)
        print("저장:", STATION_FILE)
    except Exception as e:
        print("저장 실패(직접 File > Save):", e)
    check(RDK)
    say(RDK, "배치 완료. 트리의 Demo1~4를 더블클릭하거나 python homecare_sim.py med|shelf|night|fall 로 실행하세요.")


# ======================================================================
# 초기 상태
# ======================================================================
def set_night(RDK, on):
    get(RDK, "Floor").setColor(C_NIGHT_FLOOR if on else C_FLOOR)
    get(RDK, "Walls").setColor(C_NIGHT_WALL if on else C_WALL)


def update_light(RDK):
    """켜져 있으면 벽·가구에 닿지 않는 가장 긴 조명 하나만 보이게."""
    want = None
    if Turtle.light_on:
        x, y, yaw = Turtle.last
        for name, L in zip(LIGHT_NAMES, LIGHT_LENS):
            if light_fits(x, y, yaw, L):
                want = name
                break
    if want != Turtle.light_shown:
        for name in LIGHT_NAMES:
            get(RDK, name).setVisible(1 if name == want else 0)
        Turtle.light_shown = want


def set_light(RDK, on):
    Turtle.light_on = on
    Turtle.light_shown = "?"      # 강제로 다시 맞춤
    update_light(RDK)


def reset(RDK):
    RDK.Render(False)
    st = RDK.ActiveStation()
    for name in ("Pill", "ShelfBox"):
        it = get(RDK, name)
        it.setParentStatic(st)
        it.setVisible(1)
    if RDK.Item("TB3_Rollers", ITEM_TYPE_OBJECT).Valid():
        t = Turtle(RDK)
    t.set(*HOME)
    t.attach_children()
    set_night(RDK, False)
    set_light(RDK, False)
    get(RDK, "TB3_View").setVisible(0)
    get(RDK, "TB3_View").setColor(C_VIEW)
    get(RDK, "TB3_Beacon").setColor(C_BEACON_OFF)
    get(RDK, "FallMarker").setVisible(0)
    get(RDK, "Pill").setPoseAbs(transl(STORAGE_XY[0], STORAGE_XY[1] - 20, PZ + 60 + PILL))
    get(RDK, "ShelfBox").setPoseAbs(transl(SHELF_ITEM_XY[0], SHELF_ITEM_XY[1], SHELF["levels"][3] + BOX[2]))
    get(RDK, "LiftDeck").setPoseAbs(transl(LIFT["x"], LIFT["y"], RACK_Z))
    get(RDK, "D435i").setColor(C_CAM_IDLE)
    get(RDK, "mmWave").setColor(C_SENSOR_IDLE)
    for arm in (make_soarm(RDK), make_dobot(RDK)):
        arm.attach().draw(arm.home_q())
    person_in_bed(RDK)
    RDK.Render()
    return t


def hand_over(RDK, item, z, msg):
    st = RDK.ActiveStation()
    item.setParentStatic(st)
    p = item.PoseAbs().Pos()
    say(RDK, msg)
    slide(RDK, item, p, (HAND_XY[0], HAND_XY[1], z), 1.5)


# ======================================================================
# 시연 1: 약을 침대의 어르신께
# ======================================================================
def demo_med(RDK):
    t = reset(RDK)
    pill = get(RDK, "Pill")
    so, db = make_soarm(RDK).attach(), make_dobot(RDK).attach()
    so.draw(so.home_q())
    db.draw(db.home_q())

    say(RDK, "[시연 1] 08:00 복약 일정 → 관제 서버가 약품 작업 생성")
    wait(RDK, 1.5)
    say(RDK, "SO-ARM: 보관함에서 약을 꺼내 컨베이어에 올림")
    so.pick(pill, pill.PoseAbs().Pos())
    so.place((CONV["x0"] + 60, CONV["y"], CONV_TOP + PILL))
    so.go_home()

    say(RDK, "컨베이어: 약 이송 (RP5 TCP 소켓)")
    x0, x1 = CONV["x0"] + 60, CAM_XY[0]
    slide(RDK, pill, (x0, CONV["y"], CONV_TOP + PILL), (x1, CONV["y"], CONV_TOP + PILL), 3.0)
    get(RDK, "D435i").setColor(C_CAM_OK)
    say(RDK, "D435i: 약 도착·종류 확인 (YOLO)")
    wait(RDK, 1.2)

    say(RDK, "Dobot: 약을 집어 HOME에 대기 중인 터틀봇 적재대의 약 컵에 넣음")
    db.pick(pill, pill.PoseAbs().Pos())
    db.place(t.cup(), parent=t.o)
    db.go_home()
    get(RDK, "D435i").setColor(C_CAM_IDLE)

    say(RDK, "터틀봇: 침실의 어르신께 배달 (NAV2)")
    t.drive(P_TO_BED, final_yaw=BEDSIDE[2])
    hand_over(RDK, pill, BED["h"] + 160, "터틀봇: \"어르신, 약 드실 시간이에요.\" (누운 채 손을 뻗어 약을 집음)")
    wait(RDK, 1.0)
    pill.setVisible(0)
    say(RDK, "복약 확인 → 관제에 기록, HOME 복귀")
    t.go_home(reversed(P_TO_BED[:-1]))
    say(RDK, "[시연 1 끝] 침대에서 일어나지 않고 약을 받음")


# ======================================================================
# 시연 2: 선반 물건을 침대로 (무거운 상자, 롤러 이송)
# ======================================================================
def demo_shelf(RDK):
    t = reset(RDK)
    box = get(RDK, "ShelfBox")
    deck = get(RDK, "LiftDeck")
    st = RDK.ActiveStation()

    def lift_to(z_to, sec):
        z0 = deck.PoseAbs().Pos()[2]
        n = max(2, int(sec / FRAME_DT / SPEED))
        for i in range(1, n + 1):
            deck.setPoseAbs(transl(LIFT["x"], LIFT["y"], z0 + (z_to - z0) * ease(i / n)))
            frame(RDK)

    say(RDK, "[시연 2] 어르신(침대): \"선반 맨 위 생수 상자 좀 가져다 줘\" (앱·음성 요청)")
    wait(RDK, 1.5)
    say(RDK, "터틀봇: 선반 리프트 앞으로 이동")
    t.drive([(HOME[0], 3500), (2400, 2800), (SHELF_SPOT[0], 2600), (SHELF_SPOT[0], SHELF_SPOT[1])], final_yaw=SHELF_SPOT[2])

    top = SHELF["levels"][3]
    say(RDK, "리프트 데크: 맨 위 칸(1.6m)으로 상승")
    lift_to(top, 3.0)
    say(RDK, "선반 푸셔: 상자를 리프트 데크로 밀어냄 (까치발·의자 딛기 대신)")
    slide(RDK, box, (SHELF_ITEM_XY[0], SHELF_ITEM_XY[1], top + BOX[2]), (LIFT["x"], LIFT["y"], top + BOX[2]), 1.5)
    box.setParentStatic(deck)
    say(RDK, "리프트 데크: 적재대 높이로 하강")
    lift_to(RACK_Z, 3.0)
    box.setParentStatic(st)
    say(RDK, "롤러 이송: 데크 → 터틀봇 롤러 적재대 (최대 %dkg)" % PAYLOAD_KG)
    rc = t.rack_center(RACK_Z + BOX[2])
    slide(RDK, box, (LIFT["x"], LIFT["y"], RACK_Z + BOX[2]), rc, 2.0)
    box.setParentStatic(t.o)

    say(RDK, "터틀봇: 침실의 어르신께 전달")
    t.drive([(SHELF_SPOT[0], 2600), (3900, 2800), (4000, 3150), (4800, 3150), (4800, 2450), (BEDSIDE[0], BEDSIDE[1])], final_yaw=BEDSIDE[2])
    hand_over(RDK, box, BED["h"] + BOX[2], "도착: 상자를 침대 옆으로 밀어 드림 (어르신은 누운 채 필요한 것을 꺼냄)")
    wait(RDK, 1.0)
    say(RDK, "HOME 복귀")
    t.go_home(reversed(P_TO_BED[:-1]))
    say(RDK, "[시연 2 끝] 높은 곳·무거운 물건은 로봇이")


# ======================================================================
# 시연 3: 야간 화장실 동행
# ======================================================================
def _polyline_at(pts, s):
    """폴리라인에서 길이 s 지점의 (x, y, 진행방향)."""
    acc = 0.0
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        L = math.hypot(x1 - x0, y1 - y0)
        if acc + L >= s or (x1, y1) == pts[-1]:
            u = 0.0 if L == 0 else max(0.0, min(1.0, (s - acc) / L))
            return x0 + (x1 - x0) * u, y0 + (y1 - y0) * u, math.atan2(y1 - y0, x1 - x0)
        acc += L
    return pts[-1][0], pts[-1][1], 0.0


def _length(pts):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts[:-1], pts[1:]))


def demo_night(RDK):
    t = reset(RDK)
    sensor = get(RDK, "mmWave")
    set_night(RDK, True)
    say(RDK, "[시연 3] 새벽 2시, 침실. 평소 로봇은 HOME에서 대기(카메라 송출 없음)")
    wait(RDK, 2.0)

    blink(RDK, sensor, C_SENSOR_HIT, C_SENSOR_IDLE, 4, 0.35)
    person_get_up(RDK)
    say(RDK, "mmWave: 침대에서 일어나는 움직임 감지 → 로봇 출동, 조명 켬")
    wait(RDK, 0.5)
    set_light(RDK, True)
    wait(RDK, 0.4)

    # 사람 경로. 로봇은 같은 경로를 LEAD만큼 앞서 가다가 화장실 앞 모퉁이에서 옆으로 비켜 문을 비춘다
    walk = [(RESIDENT_WAKE[0], RESIDENT_WAKE[1]), (4800, 1900), (4800, 3200), (5700, 3200), (5700, 4150)]
    lead = 700.0
    s_corner = _length(walk[:4])
    aside = [(5700, 3200), (6300, 3250)]
    sx, sy, sh = _polyline_at(walk, lead)
    t.drive(P_HOME_OUT + [(sx, sy)], final_yaw=sh)
    say(RDK, "터틀봇: \"화장실 가시나요? 앞을 비춰 드릴게요.\"")
    wait(RDK, 1.5)

    Lw = _length(walk)
    n = steps_for(Lw, 9)   # 사람 걷는 속도(프레임당 9mm)
    for i in range(1, n + 1):
        sw = Lw * i / n
        px, py, ph = _polyline_at(walk, sw)
        person_stand(RDK, px, py, ph)
        sr = sw + lead
        if sr < s_corner:
            rx, ry, rh = _polyline_at(walk, sr)
        else:
            rx, ry, rh = _polyline_at(aside, min(sr - s_corner, _length(aside)))
        t.set(rx, ry, t.yaw + ang_wrap(rh - t.yaw) * 0.25)
        frame(RDK)
        if i == int(n * 0.45):
            say(RDK, "앞길 조명 동행 중 (부축이 아닌 동행, 넘어지면 즉시 응급 모드)")
    t.face(BATH_DOOR[0], BATH_DOOR[1])
    say(RDK, "화장실 도착. 로봇은 문 밖에서 대기(욕실은 촬영하지 않음)")
    wait(RDK, 2.0)
    say(RDK, "[시연 3 끝] 어두운 길은 로봇이 먼저, 넘어지면 바로 알림")
    sensor.setColor(C_SENSOR_IDLE)


# ======================================================================
# 시연 4: 낙상 감지와 신고
# ======================================================================
def demo_fall(RDK):
    t = reset(RDK)
    sensor = get(RDK, "mmWave")
    beacon = get(RDK, "TB3_Beacon")
    view = get(RDK, "TB3_View")
    marker = get(RDK, "FallMarker")
    head = (FALL_FEET[0], FALL_FEET[1] + 1500)

    say(RDK, "[시연 4] 어르신이 혼자 침대에서 내려와 걷다가…")
    wait(RDK, 1.2)
    person_get_up(RDK)
    wait(RDK, 0.6)
    # 넘어지기 직전 자세 = 넘어진 뒤 자세(person_lie)에서 눕히기 전 상태
    person_walk(RDK, RESIDENT_WAKE, (FALL_FEET[0], FALL_FEET[1], LIE_FLIP - PERSON_FRONT_YAW), 2.0)
    wait(RDK, 0.3)
    person_fall(RDK, FALL_FEET[0], FALL_FEET[1])
    person_lie(RDK, FALL_FEET[0], FALL_FEET[1], 0)
    say(RDK, "낙상!")
    wait(RDK, 0.6)

    blink(RDK, sensor, C_SENSOR_HIT, C_SENSOR_IDLE, 6, 0.25)
    marker.setVisible(1)
    say(RDK, "mmWave: 낙상 감지, 좌표 (%.2f, %.2f) → 서버 → 터틀봇 출동 명령 (경로 A)" % (FALL_FEET[0] / 1000.0, (FALL_FEET[1] + 840) / 1000.0))
    beacon.setColor(C_BEACON_ON)
    wait(RDK, 0.8)

    a = FALL_VIEWS[0]
    t.drive(P_HOME_OUT + [(4650, 2600), a])
    t.face(head[0], head[1] - 300)
    view.setVisible(1)
    say(RDK, "카메라: 좌표 0.7m 앞 도착, 사람 발견 → 자세 '누움', 바닥 위 (YOLO Pose)")
    blink(RDK, beacon, C_BEACON_ON, C_BEACON_OFF, 6, 0.3)
    say(RDK, "10초 관찰: 움직임 없음 → 응급 확정")
    blink(RDK, beacon, C_BEACON_ON, C_BEACON_OFF, 6, 0.3)
    say(RDK, "응급 신고: emergency_started → 관제(사회복지사) 알림 + WebRTC 실시간 영상 송출")
    wait(RDK, 1.5)

    for i, v in enumerate(FALL_VIEWS):
        if i > 0:
            view.setVisible(0)
            t.drive([v])
            view.setVisible(1)
        t.face(head[0], head[1] - 300)
        view.setColor(C_FLASH)
        wait(RDK, 0.2)
        view.setColor(C_VIEW)
        say(RDK, "사진 %d/%d 업로드 (얼굴 키포인트 확인된 각도)" % (i + 1, len(FALL_VIEWS)))
        wait(RDK, 0.8)

    say(RDK, "관제: 영상으로 의식·호흡 확인 → 119 연계. 로봇은 응급 종료까지 곁에서 송출 유지")
    blink(RDK, beacon, C_BEACON_ON, C_BEACON_OFF, 8, 0.3)
    say(RDK, "[시연 4 끝] 센서가 알리고, 로봇이 가서 눈으로 확인시킨다")


# ======================================================================
# 도달 거리 검증 (셀 배치 근거)
# ======================================================================
def check(RDK=None):
    rows = []

    def row(label, arm, p):
        _, m = arm.ik(p)
        rows.append((label, arm.L1 + arm.L2, m))

    so, db = make_soarm(None), make_dobot(None)
    row("SO-ARM → 약 보관함", so, (STORAGE_XY[0], STORAGE_XY[1] - 20, PZ + 60 + PILL))
    row("SO-ARM → 컨베이어 시작점", so, (CONV["x0"] + 60, CONV["y"], CONV_TOP + PILL))
    row("Dobot → 컨베이어 끝(D435i 아래)", db, (CAM_XY[0], CONV["y"], CONV_TOP + PILL))
    cx, cy = local_to_world(HOME, *CUP_LOCAL)
    row("Dobot → HOME 터틀봇 약 컵", db, (cx, cy, RACK_Z + 5 + PILL))

    print("\n도달 거리 검증 (팔 관절 중심 기준, 여유 = 최대 도달 - 필요 거리)")
    print("%-28s %10s %10s  %s" % ("동작", "최대(mm)", "여유(mm)", "판정"))
    for label, reach, m in rows:
        print("%-28s %10.0f %10.0f  %s" % (label, reach, m, "OK" if m >= 10 else ("빠듯" if m >= 0 else "닿지 않음")))
    print("리프트 데크 상단 %dmm = 터틀봇 적재대 높이 %dmm (롤러 이송 높이 일치)" % (RACK_Z, RACK_Z))
    return rows


# ======================================================================
def run(name):
    if name == "check":
        check()
        return
    Robolink.NODELAY = True  # 리눅스에서 API 호출마다 생기는 40ms 지연 방지
    RDK = Robolink()
    if name == "build":
        build(RDK)
        return
    RDK.Render(False)
    try:
        order = ["med", "shelf", "night", "fall"]
        todo = order if name == "all" else [name]
        for i, d in enumerate(todo):
            if i > 0:
                wait(RDK, 2)
            if d == "med":
                demo_med(RDK)
            elif d == "shelf":
                demo_shelf(RDK)
            elif d == "night":
                demo_night(RDK)
            elif d == "fall":
                demo_fall(RDK)
            elif d == "reset":
                reset(RDK)
            else:
                print("알 수 없는 명령:", d)
    finally:
        RDK.Render(True)


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "build")
