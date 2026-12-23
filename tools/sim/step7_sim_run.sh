# Step 7 Gazebo 통합 시험 (WSL): bash tools/sim/step7_sim_run.sh [SV,D30,RS,LOOP10]
# sim + NAV2 + vision + 관제 서버 + 장애 프록시 + robot_node 를 띄우고 step7_sim_test.py 로 끊김·재시작·반복 시험 뒤 모두 끈다.
# 결과·로그: $TB3_SIM_OUT (기본 ~/tb3_sim_out). 시작 전 killgz 로 ROS/Gazebo 를 모두 정리하니 띄워 둔 시뮬이 있으면 먼저 확인
HERE=$(cd "$(dirname "$0")" && pwd)
export TB3_SIM_OUT=${TB3_SIM_OUT:-$HOME/tb3_sim_out}; S=$TB3_SIM_OUT; mkdir -p $S
B="bash $HERE/bg.sh"
bash $HERE/../killgz.sh | tail -1
source /opt/ros/humble/setup.bash; cd ~/ros2_ws && colcon build --symlink-install 2>&1 | tail -1; source install/setup.bash
export TURTLEBOT3_MODEL=waffle
# event_ids.json 은 지우지 않는다: 사고 번호가 다시 0001 부터면 서버 DB 에 남은 사고와 겹쳐 409
rm -f $S/ros_logs/{sim,nav,vision,proxy,robot}.log ~/.tb3/outbox.db*
bash $HERE/../server/server.sh start || exit 1
$B start sim ros2 launch tb3_home sim_home.launch.py gui:=false
for i in $(seq 1 70); do grep -qE "Spawn status|Spawn service failed" $S/ros_logs/sim.log 2>/dev/null && break; sleep 2; done
sleep 3
$B start nav ros2 launch tb3_nav nav.launch.py
for i in $(seq 1 30); do [ "$(grep -c 'Managed nodes are active' $S/ros_logs/nav.log)" -ge 2 ] && break; sleep 2; done
echo "nav active: $(grep -c 'Managed nodes are active' $S/ros_logs/nav.log)"
# 마네킹 메시 미리 로드 (보이지 않는 곳에 잠깐)
ros2 launch tb3_home spawn_figure.launch.py pose:=standing x:=5 y:=5 name:=warm >/dev/null 2>&1
ros2 service call /delete_entity gazebo_msgs/srv/DeleteEntity "{name: warm}" >/dev/null 2>&1
$B start vision ros2 launch tb3_vision vision.launch.py record_path:=$S/step7_vision.mp4
for i in $(seq 1 60); do grep -q "person_observation" $S/ros_logs/vision.log 2>/dev/null && break; sleep 2; done
# 영상: MediaMTX 가 있으면 띄운다 (tools/sim/install_stream_tools.sh). API :9997 로 경로 확인
MEDIAMTX=${MEDIAMTX:-$HOME/tb3_tools/mediamtx}
if [ -x $MEDIAMTX ]; then MTX_API=yes $B start mtx $MEDIAMTX $HOME/tb3_tools/mediamtx.yml; else echo "MediaMTX 없음 → 영상 시험 생략"; fi
$B start proxy python3 -u $HERE/../server/fault_proxy.py --port 8081
sleep 1
$B start robot ros2 launch tb3_core robot.launch.py server_url:=http://127.0.0.1:8081 extra_params:=$HERE/sim_overrides.yaml
python3 -u $HERE/step7_sim_test.py $1
$B stop robot >/dev/null; $B stop mtx >/dev/null 2>&1; $B stop proxy >/dev/null; bash $HERE/../server/server.sh stop; $B stop vision >/dev/null; $B stop nav >/dev/null; $B stop sim >/dev/null
bash $HERE/../killgz.sh | tail -1
