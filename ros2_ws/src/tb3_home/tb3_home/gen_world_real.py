#!/usr/bin/env python3
"""실물 아레나(12/21 SLAM 지도 real-home) 그대로의 Gazebo 월드 생성기.

    python3 gen_world_real.py [지도.yaml] > ../worlds/real_home.world

- 벽: 지도(5cm 칸)의 점유 칸을 아레나 범위 안에서 직사각형으로 묶어 높이 WALL_H 로 세운다 → AMCL 이 실물과 같은 지도로 위치를 잡음.
  map 좌표 == 월드 좌표 (로봇은 HOME 도킹 자리에서 스폰).
- HOME ArUco 마커: 오른쪽(+x) 벽 안쪽 면, -x 를 바라봄.
- 침대(빨간 블록 2개를 쌓은 것): 별도 모델 'bed' → 장면 4 에서 지우고 가로로 눕힌 블록(occluder)을 놓는다 (scene_real.py).
치수 중 지도에 없는 것은 12/22 사진에서 어림한 값 (# 실측 필요).
"""
import os
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gen_world import ARUCO_4X4_ID0, box_link  # noqa: E402

ARENA = (-2.62, -1.30, 0.45, 0.62)     # 아레나 범위 x0, y0, x1, y1 (바깥 잡음 칸 제외)
WALL_H = 0.25                          # 벽 높이 (나무판·블록 벽 어림, # 실측 필요)

# HOME 마커: 지도상 오른쪽 벽 안쪽 칸 x=0.26 (라이다로는 0.317, 칸 5cm 안의 차이)
HOME_FACE_X = 0.26
HOME_Y = -0.18                         # 12/22 도킹 자리 y -0.19 에서 마커 옆 오차 약 0
HOME_Z = 0.11                          # 마커 가운데 높이 (# 실측 필요)
MARKER_SIZE = 0.10                     # dock_aruco_size (검은 사각형 한 변)
PLATE_SIZE = 0.14

# 침대 = 빨간 블록 2개 쌓음, 침실 왼쪽 위 모서리 (# 실측 필요: 블록 크기·자리)
BRICK = (0.23, 0.11, 0.055)            # 블록 하나 (길이, 폭, 높이)
BED_XY = (-2.39 + BRICK[0] / 2, 0.43 - BRICK[1] / 2)   # 왼쪽 벽·윗벽에 붙임


def wall_boxes(map_yaml):
    """점유 칸 → 축 정렬 직사각형 (가로 구간을 만들고, 같은 구간이 이어지는 행을 합침)."""
    import cv2
    y = yaml.safe_load(open(map_yaml)); im = cv2.imread(os.path.join(os.path.dirname(map_yaml), y['image']), 0)
    r = y['resolution']; ox, oy = y['origin'][:2]; h, w = im.shape
    inz = lambda x, yy: any(z[0] < x < z[2] and z[1] < yy < z[3] for z in CELL_ZONES)
    occ = [[im[v, u] < 50 and inz(ox + (u + .5) * r, oy + (h - v - .5) * r) for u in range(w)] for v in range(h)]
    open_runs, boxes = {}, []
    for v in range(h + 1):
        runs = set()
        if v < h:
            u = 0
            while u < w:
                if occ[v][u]:
                    e = u
                    while e + 1 < w and occ[v][e + 1]: e += 1
                    runs.add((u, e)); u = e + 1
                else:
                    u += 1
        for k in list(open_runs):
            if k not in runs:
                v0 = open_runs.pop(k); boxes.append((k[0], k[1], v0, v - 1))
        for k in runs:
            open_runs.setdefault(k, v)
    out = []
    for u0, u1, v0, v1 in boxes:
        x0, x1 = ox + u0 * r, ox + (u1 + 1) * r
        y1, y0 = oy + (h - v0) * r, oy + (h - v1 - 1) * r
        out.append(((x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0))
    return out


# 큰 벽은 지도 경계점에 직선을 맞춘 평평한 판 (지도 좌표가 아레나에 대해 약 4.7° 돌아 있어 칸 상자로 세우면 계단 →
# 라이다 벽 각도가 흔들려 HOME 정차 보정이 ±5° 로 진동했음, 12/22). (이름, 스캔 시작점에서 찾는 방향, 범위)
#   방향 +x: 고정 y 마다 x0 에서 +x 로 첫 점유 칸, 범위는 y 구간 / +y: 고정 x 마다 y0 에서 +y 로 ...
WALL_FITS = [
    ('home', '+x', 0.0, (-0.95, 0.36)),
    ('living_top', '+y', 0.0, (-1.42, 0.24)),
    ('bed_top', '+y', 0.0, (-2.40, -1.48)),
    ('bed_left', '-x', -2.0, (-0.72, 0.45)),
    ('bottom', '-y', -0.6, (-2.05, -0.10)),
    ('part_living', '-x', -1.2, (-0.37, 0.40)),
    ('part_bed', '+x', -1.8, (-0.37, 0.40)),
]
CELL_ZONES = [(-2.62, -1.30, -2.0, -0.70), (-0.12, -1.30, 0.45, -0.75)]   # 둥근 아래 모서리만 칸 상자
FIT_RANGE = {'home': (-0.9, 0.3), 'living_top': (-1.35, 0.15), 'bed_top': (-2.3, -1.6), 'bed_left': (-0.65, 0.4),
             'bottom': (-2.0, -0.2), 'part_living': (-0.3, 0.35), 'part_bed': (-0.3, 0.35)}
T = 0.05                                 # 판 두께 (면 바깥쪽으로)


def fitted_walls(map_yaml):
    """WALL_FITS 마다 안쪽 면 직선 (a, b: 면 좌표 = b + a*t) 을 맞춰 회전 상자로. 반환: (이름, cx, cy, 길이, 두께, yaw)."""
    import math
    import cv2
    import numpy as np
    y = yaml.safe_load(open(map_yaml)); im = cv2.imread(os.path.join(os.path.dirname(map_yaml), y['image']), 0)
    r = y['resolution']; ox, oy = y['origin'][:2]; h, w = im.shape
    occ = lambda x, yy: (lambda u, v: 0 <= u < w and 0 <= v < h and im[v, u] < 50)(int((x - ox) / r), int(h - (yy - oy) / r))
    out, faces = [], {}
    for name, d, start, (t0, t1) in WALL_FITS:
        f0, f1 = FIT_RANGE[name]; P = []
        for t in np.arange(f0, f1 + 1e-6, r):
            sgn = 1 if d[0] == '+' else -1
            for k in range(60):
                c = start + sgn * k * r
                hit = occ(c, t) if d[1] == 'x' else occ(t, c)
                if hit:
                    P.append((t, c - sgn * r / 2)); break      # 첫 점유 칸의 안쪽 가장자리 근처
        P = np.array(P); a, b = np.polyfit(P[:, 0], P[:, 1], 1)
        faces[name] = (a, b, d)
        # 면 직선 위 두 끝점 → 바깥쪽으로 T/2 밀어 상자 가운데
        p0 = (b + a * t0, t0) if d[1] == 'x' else (t0, b + a * t0)
        p1 = (b + a * t1, t1) if d[1] == 'x' else (t1, b + a * t1)
        L = math.dist(p0, p1); ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
        nx, ny = (-math.sin(ang), math.cos(ang))                  # 왼쪽 법선
        out_dir = (1, 0) if d == '+x' else (-1, 0) if d == '-x' else (0, 1) if d == '+y' else (0, -1)
        if nx * out_dir[0] + ny * out_dir[1] < 0: nx, ny = -nx, -ny
        cx, cy = (p0[0] + p1[0]) / 2 + nx * T / 2, (p0[1] + p1[1]) / 2 + ny * T / 2
        out.append((name, cx, cy, L, T, ang, np.degrees(math.atan(a))))
    return out, faces


def aruco_link():
    """+x 벽 안쪽 면에 붙어 -x 를 바라보는 마커. 로봇이 +x 를 볼 때 화면 왼쪽 = +y."""
    plate_x, cell_x, cell = HOME_FACE_X - 0.0015, HOME_FACE_X - 0.0030, MARKER_SIZE / 6.0
    vis = [f"""
        <visual name="plate"><pose>{plate_x:.4f} {HOME_Y:.4f} {HOME_Z:.4f} 0 0 0</pose>
          <geometry><box><size>0.0020 {PLATE_SIZE:.4f} {PLATE_SIZE:.4f}</size></box></geometry>
          <material><ambient>1 1 1 1</ambient><diffuse>1 1 1 1</diffuse><emissive>0.35 0.35 0.35 1</emissive></material></visual>"""]
    for rr, row in enumerate(ARUCO_4X4_ID0):
        z = HOME_Z + (2.5 - rr) * cell
        for c, b in enumerate(row):
            if b == 0:
                yy = HOME_Y + (2.5 - c) * cell          # col 0 = 화면 왼쪽 = +y
                vis.append(f"""
        <visual name="c{rr}{c}"><pose>{cell_x:.5f} {yy:.5f} {z:.5f} 0 0 0</pose>
          <geometry><box><size>0.0020 {cell:.5f} {cell:.5f}</size></box></geometry>
          <material><ambient>0.02 0.02 0.02 1</ambient><diffuse>0.02 0.02 0.02 1</diffuse></material></visual>""")
    return f'\n      <link name="aruco_home">{"".join(vis)}\n      </link>'


def bricks_model(name, x, y, yaw, layout='stack'):
    """빨간 블록 2개. stack: 쌓음(침대) / row: 길이 방향으로 나란히 세움(가림막, 장면 4)."""
    L, W, H = BRICK
    if layout == 'stack':
        links = [box_link('b0', 0, 0, H / 2, L, W, H, '0.75 0.15 0.12 1'), box_link('b1', 0, 0, H * 1.5, L, W, H, '0.80 0.20 0.15 1')]
    else:   # 블록을 옆으로 세워(높이 W) 길이 방향으로 이어 붙임 → 길이 2L, 높이 W
        links = [box_link('b0', -L / 2, 0, W / 2, L, H, W, '0.75 0.15 0.12 1'), box_link('b1', L / 2, 0, W / 2, L, H, W, '0.80 0.20 0.15 1')]
    return f"""<?xml version="1.0"?><sdf version="1.6"><model name="{name}"><static>true</static>
      <pose>{x:.4f} {y:.4f} 0 0 0 {yaw:.4f}</pose>{''.join(links)}</model></sdf>"""


def main():
    mp = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser('~/maps/real-home.yaml')
    boxes = wall_boxes(mp)
    links = [box_link(f'w{i}', x, y, WALL_H / 2, sx, sy, WALL_H, '0.86 0.78 0.62 1') for i, (x, y, sx, sy) in enumerate(boxes)]
    fits, faces = fitted_walls(mp)
    for name, cx, cy, L, th, ang, tilt in fits:
        links.append(box_link(name, cx, cy, WALL_H / 2, L, th, WALL_H, '0.86 0.78 0.62 1', yaw=ang))
        print(f'<!-- {name}: 길이 {L:.2f}m, 기울기 {tilt:+.1f}° -->', file=sys.stderr)
    global HOME_FACE_X
    a, b, _ = faces['home']; HOME_FACE_X = b + a * HOME_Y    # 마커는 맞춘 HOME 면 위 (기울기는 무시: 4.7° → 마커 폭 안 0.4cm)
    links.append(aruco_link())
    bed = bricks_model('bed', *BED_XY, 0.0)
    bed_inner = bed[bed.index('<model'):bed.index('</sdf>')]
    print(f"""<?xml version="1.0"?>
<!-- 자동 생성: tb3_home/gen_world_real.py ({os.path.basename(mp)}, 벽 상자 {len(boxes)}개) -->
<sdf version="1.6">
  <world name="real_home">
    <light type="directional" name="sun">
      <cast_shadows>false</cast_shadows><pose>0 0 10 0 0 0</pose>
      <diffuse>0.8 0.8 0.8 1</diffuse><specular>0.2 0.2 0.2 1</specular><direction>-0.5 0.1 -0.9</direction>
    </light>
    <model name="ground_plane"><static>true</static><link name="link">
      <collision name="collision"><geometry><plane><normal>0 0 1</normal><size>100 100</size></plane></geometry>
        <surface><friction><ode><mu>100</mu><mu2>50</mu2></ode></friction></surface></collision>
      <visual name="visual"><cast_shadows>false</cast_shadows><geometry><plane><normal>0 0 1</normal><size>100 100</size></plane></geometry>
        <material><ambient>0.55 0.55 0.55 1</ambient><diffuse>0.55 0.55 0.55 1</diffuse></material></visual></link></model>
    <physics type="ode"><real_time_update_rate>1000.0</real_time_update_rate><max_step_size>0.001</max_step_size><real_time_factor>1</real_time_factor></physics>
    <scene><shadows>false</shadows></scene>
    <plugin name="gazebo_ros_state" filename="libgazebo_ros_state.so"><ros><namespace>/gazebo</namespace></ros><update_rate>10</update_rate></plugin>
    <model name="real_home"><static>true</static>{''.join(links)}
    </model>
    {bed_inner}
  </world>
</sdf>""")


if __name__ == '__main__':
    main()
