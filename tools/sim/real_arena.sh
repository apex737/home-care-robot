#!/bin/bash
# 실물 아레나 시뮬 (sim2real 준비): 12/21 실물 지도 그대로의 Gazebo 월드 + 리얼센스 카메라 + 실물 설정(real_overrides).
#
#   bash tools/sim/real_arena.sh up        # Gazebo(+RViz·판정 화면) → NAV2(nav2_params_real) → 비전 → 관제 서버 → 로봇(HOME 대기)
#                                          #   GUI=false 면 화면 없이
#   bash tools/sim/real_arena.sh scene N   # 시연 장면 N 실행 (1 HOME→침실→도킹, 2 복약, 3 낙상, 4 가려진 사람) → scenario_real.py
#   bash tools/sim/real_arena.sh log       # 로봇 판단 로그
#   bash tools/sim/real_arena.sh down      # 전부 끄기
# 통신은 노트북 안에서만 (ROS_DOMAIN_ID=30, ROS_LOCALHOST_ONLY=1) → Pi 와 섞이지 않음. 로그: ~/tb3_sim_out/ros_logs
HERE=$(cd "$(dirname "$0")" && pwd); REPO=$(cd "$HERE/../.." && pwd)
export TB3_SIM_OUT=${TB3_SIM_OUT:-$HOME/tb3_sim_out}; S=$TB3_SIM_OUT; mkdir -p $S/ros_logs
export ROS_DOMAIN_ID=${SIM_DOMAIN:-30} ROS_LOCALHOST_ONLY=1 TURTLEBOT3_MODEL=waffle
export TB3_WORLD=real_home.world TB3_CAMERA=realsense TB3_REAL_OVERRIDES=$REPO/tools/real/real_overrides.yaml
B="bash $HERE/bg.sh"
source /opt/ros/humble/setup.bash; source ~/ros2_ws/install/setup.bash
MAP=${MAP:-$HOME/maps/real-home.yaml}; ROOMS=${MAP%.yaml}_rooms.yaml
HOME_POSE=(0.124 -0.19 0.0)        # 시뮬 HOME 도킹 자리 (벽 안쪽 면 0.26 - 정차 0.20 + 라이다 0.064)

case "$1" in
  up)
    bash $REPO/tools/killgz.sh | tail -1
    (cd ~/ros2_ws && colcon build --symlink-install --packages-select tb3_home tb3_core tb3_nav tb3_vision 2>&1 | tail -1)
    G=${GUI:-true}
    rm -f $S/ros_logs/{sim,nav,vision,robot,pi,view}.log ~/.tb3/outbox.db*
    $B start sim ros2 launch tb3_home sim_home.launch.py gui:=$G x_pose:=${HOME_POSE[0]} y_pose:=${HOME_POSE[1]} yaw:=${HOME_POSE[2]}
    for i in $(seq 1 70); do grep -qE "Spawn status|Spawn service failed" $S/ros_logs/sim.log 2>/dev/null && break; sleep 2; done
    sleep 3
    $B start nav ros2 launch tb3_nav nav.launch.py rviz:=$G map:=$MAP params_file:=$(ros2 pkg prefix tb3_home)/share/tb3_home/config/nav2_params_real.yaml
    for i in $(seq 1 30); do [ "$(grep -c 'Managed nodes are active' $S/ros_logs/nav.log)" -ge 2 ] && break; sleep 2; done
    ros2 launch tb3_home spawn_figure.launch.py pose:=standing x:=5 y:=5 name:=warm >/dev/null 2>&1   # 메시 미리 로드
    ros2 service call /delete_entity gazebo_msgs/srv/DeleteEntity "{name: warm}" >/dev/null 2>&1
    HFOV=$(sed -n 's/^ *camera_hfov: *\([0-9.]*\).*/\1/p' $REPO/tools/real/real_overrides.yaml | head -1)
    $B start vision ros2 launch tb3_vision vision.launch.py imgsz:=${VISION_IMGSZ:-960} camera_hfov:=$HFOV
    for i in $(seq 1 60); do grep -q "person_observation" $S/ros_logs/vision.log 2>/dev/null && break; sleep 2; done
    [ "$G" = true ] && $B start view ros2 run rqt_image_view rqt_image_view /vision/annotated/compressed
    bash $REPO/tools/server/server.sh start || echo '경고: 관제 서버 없이 계속'
    sleep 1
    OV=$S/real_arena_run.yaml; sed "s|^\( *rooms_file:\).*|\1 $ROOMS|" $HERE/real_arena.yaml > $OV
    $B start robot ros2 launch tb3_core robot.launch.py extra_params:=$REPO/tools/real/real_overrides.yaml,$OV
    $B start pi ros2 launch tb3_pi pi_io.launch.py backend:=log
    echo "준비 완료 (도메인 $ROS_DOMAIN_ID). 로봇은 HOME 에서 대기. 장면: bash $0 scene 1~4"
    ;;
  scene) shift; python3 -u $HERE/scenario_real.py "$@" ;;
  log)   tail -n 30 -f $S/ros_logs/robot.log | grep --line-buffered -E "경로|정책|응급|명령|독|복약|탐색" | sed -u 's/.*\[tb3_robot\]: //' ;;
  down)  for n in pi robot view vision nav sim; do $B stop $n >/dev/null 2>&1; done; bash $REPO/tools/server/server.sh stop; bash $REPO/tools/killgz.sh | tail -1 ;;
  *)     sed -n '2,10p' "$0" ;;
esac
