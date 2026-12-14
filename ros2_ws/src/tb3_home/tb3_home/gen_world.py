#!/usr/bin/env python3
"""home_01.world 생성기 — 강의장 구석 데모 아레나(2m x 3m, 침실 + 거실).

벽·가구 좌표를 여기서 고치고 다시 실행하면 된다.
    python3 gen_world.py > ../worlds/home_01.world

실물 아레나 기준 (12/12 결정, 실측 전 보수적 추정)
- 바닥 2m x 3m, 벽은 높이 30~40cm 가방·상자 → 시뮬 벽 높이 0.35m
- TurtleBot3 Waffle 라이다 높이 0.132m, 카메라 약 0.12m (URDF 기준)
  → 라이다에 찍히려면 0.15m 이상이어야 한다. 침대·소파도 0.15m 이상으로 둔다.
- 로봇을 월드 원점 (0,0), yaw 0 에서 출발시킨다.
  slam_toolbox 는 '로봇이 처음 선 자리'를 map 원점으로 삼으므로 map 좌표 == 월드 좌표가 된다.
- 실측 후에는 X0~Y1·PARTITION_X·DOOR 값만 바꾸고 다시 생성 → step1 과정(약 10분)을 반복하면 된다.

배치 (map 좌표, m)
    y=1.0  +-----------------------------+------------------+
           |                             |           [bed]  |
           |  living                    door    bedroom     |
           |          (0,0)=start  ->    |                  |
           |                             |                  |
    y=-1.0 +-----------------------------+------------------+
    (12/14) 거실 아랫벽 x=-0.61~-0.19 에 독 홈(바깥으로 0.35m)과 입구 V자 가이드. 저장 맵(home-01.pgm)은 독 이전 것이라
    입구가 벽으로 남아 있다 → 독 앞 목표점까지만 NAV2, 그 뒤는 라이다·오도메트리 직진(tb3_core/dock.py)이라 문제없음
    (12/12 변경) 소파·탁자 제거, 침대는 오른쪽 위 모서리에 붙임. 실물 아레나도 침대 역할 상자 하나만 둔다.
    작은 아레나에서 가구가 여유 구역(inflation 0.35m)을 차지해 순찰·다시 보기 지점이 부족했음
         x=-1.0                        x=0.8              x=2.0
"""
import math

WALL_T = 0.15   # 벽 두께 (가방·상자 두께 정도)
WALL_H = 0.35   # 벽 높이 (실물 30~40cm)

X0, X1, Y0, Y1 = -1.0, 2.0, -1.0, 1.0   # 바깥 벽 중심선 (3m x 2m)
PARTITION_X = 0.8                       # 거실 | 침실 칸막이
DOOR = (-0.4, 0.4)                      # 칸막이 문의 '실제 통로' 구간 y (폭 0.8m: 로봇 지름 0.44m + 양쪽 여유)

# 독(12/14): 거실 아랫벽 바깥으로 낸 홈. 로봇(폭 0.306m)이 앞으로 들어가 앞면이 안쪽 벽 가까이에 멈춘다.
# 실물은 입구 V자 가이드가 정렬을 맡는다 → 시뮬도 같은 45° 가이드를 둔다 (NAV2 도착 오차 xy 0.15m 를 받아 줌)
DOCK_X = (-0.61, -0.19)                 # 홈 입구 안쪽 폭 0.42m (로봇 양옆 약 5cm 여유)
DOCK_DEPTH = 0.35                       # 아랫벽 안쪽 면에서 홈 안쪽 벽 면까지
DOCK_FLARE = 0.15                       # V자 가이드: 입구 양옆으로 45° 로 0.15m 벌어짐 (거실 쪽으로 0.15m 튀어나옴)
DOCK_T = 0.04                           # 홈·가이드 판 두께

# (x1, y1, x2, y2) 축 정렬 벽 선분
WALLS = [
    # 아랫벽은 독 입구 자리를 비운다 (양 끝 WALL_T/2 늘림을 미리 빼서 입구 폭을 정확히)
    (X0, Y0, DOCK_X[0] - WALL_T / 2, Y0),
    (DOCK_X[1] + WALL_T / 2, Y0, X1, Y0),
    (X0, Y1, X1, Y1),
    (X0, Y0, X0, Y1),
    (X1, Y0, X1, Y1),
    # 벽 생성 시 양 끝을 WALL_T/2 씩 늘리므로, 문 쪽 끝은 미리 그만큼 줄여 통로 폭을 정확히 맞춘다
    (PARTITION_X, Y0, PARTITION_X, DOOR[0] - WALL_T / 2),
    (PARTITION_X, DOOR[1] + WALL_T / 2, PARTITION_X, Y1),
]

# 가구: name, 중심 x, y, 크기 sx, sy, sz, 색 — 280mm 마네킹이 누울 수 있는 크기
# 침대는 벽 안쪽 면(바깥 벽 중심선 − WALL_T/2)에 틈 없이 붙인다
BED_SX, BED_SY = 0.30, 0.45
FURNITURE = [
    ("bed", X1 - WALL_T / 2 - BED_SX / 2, Y1 - WALL_T / 2 - BED_SY / 2, BED_SX, BED_SY, 0.15, "0.85 0.85 0.95 1"),
]


def dock_boxes():
    """독 홈(바깥 3면)과 입구 V자 가이드 2장: (name, x, y, sx, sy, yaw)."""
    xl, xr = DOCK_X
    face = Y0 + WALL_T / 2                      # 아랫벽 안쪽 면 (거실 쪽)
    back = Y0 + WALL_T / 2 - DOCK_DEPTH         # 홈 안쪽 벽 면
    outer = Y0 - WALL_T / 2                     # 아랫벽 바깥 면
    side_len = outer - back + DOCK_T            # 홈 옆벽: 아랫벽 바깥 면 ~ 안쪽 벽 바깥까지
    yc = (outer + back - DOCK_T) / 2
    f = DOCK_FLARE
    flare_len = f * math.sqrt(2)
    o = DOCK_T / 2 / math.sqrt(2)
    return [
        ('dock_left', xl - DOCK_T / 2, yc, DOCK_T, side_len, 0.0),
        ('dock_right', xr + DOCK_T / 2, yc, DOCK_T, side_len, 0.0),
        ('dock_back', (xl + xr) / 2, back - DOCK_T / 2, xr - xl + 2 * DOCK_T, DOCK_T, 0.0),
        # 가이드: 입구 모서리(face)에서 거실 쪽으로 45° 벌어짐
        # 판 두께만큼 바깥으로 밀어 안쪽 면이 입구 모서리를 지나게 (입구 폭 0.42m 를 줄이지 않게)
        ('dock_flare_l', xl - f / 2 - o, face + f / 2 - o, flare_len, DOCK_T, -math.pi / 4),
        ('dock_flare_r', xr + f / 2 + o, face + f / 2 - o, flare_len, DOCK_T, math.pi / 4),
    ]


def box_link(name, x, y, z, sx, sy, sz, rgba, yaw=0.0):
    return f"""
      <link name="{name}">
        <pose>{x:.3f} {y:.3f} {z:.3f} 0 0 {yaw:.4f}</pose>
        <collision name="col"><geometry><box><size>{sx:.3f} {sy:.3f} {sz:.3f}</size></box></geometry></collision>
        <visual name="vis">
          <geometry><box><size>{sx:.3f} {sy:.3f} {sz:.3f}</size></box></geometry>
          <material><ambient>{rgba}</ambient><diffuse>{rgba}</diffuse></material>
        </visual>
      </link>"""


def main():
    links = []
    for i, (x1, y1, x2, y2) in enumerate(WALLS):
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        if y1 == y2:   # 가로벽: 양 끝을 두께/2 만큼 늘려 모서리를 막는다
            sx, sy = abs(x2 - x1) + WALL_T, WALL_T
        else:          # 세로벽
            sx, sy = WALL_T, abs(y2 - y1) + WALL_T
        links.append(box_link(f"wall_{i}", cx, cy, WALL_H / 2, sx, sy, WALL_H, "0.9 0.9 0.85 1"))
    for name, x, y, sx, sy, sz, rgba in FURNITURE:
        links.append(box_link(name, x, y, sz / 2, sx, sy, sz, rgba))
    for name, x, y, sx, sy, yaw in dock_boxes():
        links.append(box_link(name, x, y, WALL_H / 2, sx, sy, WALL_H, "0.75 0.85 0.75 1", yaw))

    print(f"""<?xml version="1.0"?>
<!-- 자동 생성 파일: tb3_home/gen_world.py 를 고치고 다시 생성할 것 -->
<sdf version="1.6">
  <world name="home_01">
    <!-- model://ground_plane, model://sun 을 include 하면 gzserver 가 온라인 모델 DB 조회로 멈출 수 있어 직접 정의 -->
    <light type="directional" name="sun">
      <cast_shadows>false</cast_shadows>
      <pose>0 0 10 0 0 0</pose>
      <diffuse>0.8 0.8 0.8 1</diffuse>
      <specular>0.2 0.2 0.2 1</specular>
      <direction>-0.5 0.1 -0.9</direction>
    </light>
    <model name="ground_plane">
      <static>true</static>
      <link name="link">
        <collision name="collision">
          <geometry><plane><normal>0 0 1</normal><size>100 100</size></plane></geometry>
          <surface><friction><ode><mu>100</mu><mu2>50</mu2></ode></friction></surface>
        </collision>
        <visual name="visual">
          <cast_shadows>false</cast_shadows>
          <geometry><plane><normal>0 0 1</normal><size>100 100</size></plane></geometry>
          <material><ambient>0.7 0.7 0.7 1</ambient><diffuse>0.7 0.7 0.7 1</diffuse></material>
        </visual>
      </link>
    </model>
    <physics type="ode">
      <real_time_update_rate>1000.0</real_time_update_rate>
      <max_step_size>0.001</max_step_size>
      <real_time_factor>1</real_time_factor>
    </physics>
    <scene><shadows>false</shadows></scene>
    <model name="home_01">
      <static>true</static>{''.join(links)}
    </model>
  </world>
</sdf>""")


if __name__ == "__main__":
    main()
