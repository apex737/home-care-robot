#!/usr/bin/env python3
"""home_01.world 생성기.

방 4개짜리 집(7m x 6m)을 SDF로 만든다. 벽·가구 좌표를 여기서 고치고 다시 실행하면 된다.
    python3 gen_world.py > ../worlds/home_01.world

좌표 설계 포인트
- 로봇을 월드 원점 (0,0), yaw 0 에서 출발시킨다.
  slam_toolbox 는 '로봇이 처음 선 자리'를 map 원점으로 삼기 때문에,
  이렇게 하면 map 좌표 == Gazebo 월드 좌표가 되어 방 경계를 그대로 옮겨 쓸 수 있다.
- 라이다(LDS) 높이가 약 0.17m 라서, 그 높이에 걸리는 물체만 맵에 찍힌다.

방 배치 (map 좌표, m)
    y=4.5 +-----------------------+----------------+
          |  bedroom              |  bathroom      |
          |  [bed]       [wardrobe]|     [tub]     |
    y=2.0 +---- door ----+--------+---- door ------+
          |  living              door   kitchen    |
          | [shelf]    (0,0)=start |      [counter]|
          |  [sofa]                |               |
   y=-1.5 +------------------------+---------------+
        x=-2.5                   x=2.0           x=4.5
"""

WALL_T = 0.15   # 벽 두께
WALL_H = 1.0    # 벽 높이 (라이다·카메라엔 충분)

# (x1, y1, x2, y2) 축 정렬 벽 선분. 문은 선분 사이를 비워서 만든다(폭 1.0m).
WALLS = [
    # 외벽
    (-2.5, -1.5, 4.5, -1.5),
    (-2.5, 4.5, 4.5, 4.5),
    (-2.5, -1.5, -2.5, 4.5),
    (4.5, -1.5, 4.5, 4.5),
    # y=2.0 가로벽: bedroom 문 x[-0.5,0.5], bathroom 문 x[2.5,3.5]
    (-2.5, 2.0, -0.5, 2.0),
    (0.5, 2.0, 2.5, 2.0),
    (3.5, 2.0, 4.5, 2.0),
    # x=2.0 세로벽 (living | kitchen): 문 y[0.0,1.0]
    (2.0, -1.5, 2.0, 0.0),
    (2.0, 1.0, 2.0, 2.0),
    # x=1.5 세로벽 (bedroom | bathroom), 문 없음
    (1.5, 2.0, 1.5, 4.5),
]

# 가구: name, 중심 x, y, 크기 sx, sy, sz, 색
FURNITURE = [
    ("bed",      -1.4,  3.7, 2.0, 1.4, 0.45, "0.85 0.85 0.95 1"),
    ("sofa",     -1.2, -1.0, 2.0, 0.8, 0.45, "0.45 0.30 0.20 1"),
    ("shelf",    -2.25, 1.0, 0.4, 1.2, 1.2,  "0.55 0.40 0.25 1"),
    ("wardrobe", 1.15,  4.0, 0.5, 1.0, 1.5,  "0.60 0.45 0.30 1"),
    ("counter",  4.1,  -0.4, 0.6, 1.8, 0.9,  "0.80 0.80 0.80 1"),
    ("bathtub",  3.6,   4.0, 1.6, 0.8, 0.5,  "1.00 1.00 1.00 1"),
    ("toilet",   2.0,   4.2, 0.4, 0.5, 0.4,  "1.00 1.00 1.00 1"),
]


def box_link(name, x, y, z, sx, sy, sz, rgba):
    return f"""
      <link name="{name}">
        <pose>{x:.3f} {y:.3f} {z:.3f} 0 0 0</pose>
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
