#!/bin/bash
# 실물 TurtleBot3 시연 (노트북 쪽). Pi 에서 bringup·카메라·tb3_pi 가 먼저 떠 있어야 한다.
#
#   bash tools/real/up.sh up        # 점검(preflight) → NAV2 → 비전 → MediaMTX → 로봇 노드 (+ RViz 디버그 화면)
#   bash tools/real/up.sh status    # 띄운 프로세스와 로그 끝줄
#   bash tools/real/up.sh log [이름] # 로그 따라 보기 (기본 robot). 이름: nav vision mtx robot rviz
#   bash tools/real/up.sh rviz      # RViz 디버그 화면만 다시 띄우기
#   bash tools/real/up.sh down      # 노트북 쪽 전부 끄기 (Pi 는 건드리지 않음)
#
# 환경 변수 (기본값)
#   MAP=~/maps/current.yaml (map.sh save 가 만듦. 없으면 시뮬 home-01.yaml)
#   CAM_TOPIC=/camera/camera/color/image_raw/compressed
#   VLM=0 (1 이면 애매할 때 VLM 에 묻기: 서버를 띄우고 tools/vlm/vlm_on.yaml 을 더함. down 은 VLM 서버도 끔)
#   VISION_IMGSZ=960 (YOLO 입력 크기, 12/21 실물 비교로 정함)  VISION_MODEL= (빈 값 = vision.yaml 의 yolo26m-pose)
#   RVIZ=true  SKIP_PREFLIGHT=0  STRICT=0 (1 이면 점검 FAIL 시 띄우지 않음)
#   GUARD=1 (12/22 sim2real 기본): 시뮬(tools/sim/real_arena.sh)과 같은 구성 — NAV2 nav2_params_real, 관제 서버,
#           demo_real.yaml(HOME 대기). 모든 속도 명령은 /cmd_vel_laptop → Pi nav_guard.py(Wi-Fi 끊김·장애물 검사) → /cmd_vel.
#           Pi 에 batt_watch(10.8V)·guard 를 띄우고, HOME 정차 자리로 위치를 맞춘다(nav_once locate). GUARD=0 이면 예전 방식
#   덮어쓰기 순서 (있는 것만): real_overrides.yaml → ~/tb3_demo/real_measure.yaml(sensors.sh 카메라 실측)
#                              → ~/tb3_demo/real_map.yaml(map.sh: rooms_file) → DEMO_YAML=~/tb3_demo/robot_demo.yaml
# 로그: $TB3_REAL_OUT/ros_logs (기본 ~/tb3_real_out)
HERE=$(cd "$(dirname "$0")" && pwd); REPO=$(cd "$HERE/../.." && pwd)
source /opt/ros/humble/setup.bash; source ~/ros2_ws/install/setup.bash; export ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-15}
H=$(cat ~/tb3_demo/pi_host 2>/dev/null); GUARD=${GUARD:-1}
export TB3_SIM_OUT=${TB3_REAL_OUT:-$HOME/tb3_real_out}; L=$TB3_SIM_OUT/ros_logs; mkdir -p $L   # bg.sh 가 이 경로에 로그·pid
B="bash $REPO/tools/sim/bg.sh"
if [ -z "$MAP" ]; then
  MAP=$HOME/maps/current.yaml; [ -f $MAP ] || MAP=$(ros2 pkg prefix tb3_home)/share/tb3_home/maps/home-01.yaml
fi
CAM_TOPIC=${CAM_TOPIC:-/camera/camera/color/image_raw/compressed}
DEMO_YAML=${DEMO_YAML:-$HOME/tb3_demo/robot_demo.yaml}
NAMES="robot beat mtx vision nav rviz"

rviz_up() { $B start rviz rviz2 -d $HERE/debug.rviz; }

case "$1" in
  up)
    if [ "${SKIP_PREFLIGHT:-0}" != 1 ]; then
      bash $HERE/preflight.sh || { [ "${STRICT:-0}" = 1 ] && { echo "STRICT=1: 점검 실패로 중단"; exit 1; }
                                   echo "점검 FAIL 이 있지만 계속 띄웁니다 (멈추려면 STRICT=1)"; }
    fi
    for n in $NAMES; do [ -f $L/$n.pid ] && $B stop $n >/dev/null 2>&1; done
    rm -f $L/{nav,vision,mtx,robot,rviz,beat}.log ~/.tb3/outbox.db*
    echo "지도: $MAP"
    if [ "$GUARD" = 1 ]; then
      scp -q $HERE/nav_guard.py $HERE/batt_watch.py $H:~/dock_test/ || { echo "Pi 접속 실패"; exit 1; }
      ssh -o BatchMode=yes $H 'tmux has-session -t battwatch 2>/dev/null || tmux new-session -d -s battwatch "bash -c \"source /opt/ros/humble/setup.bash; export ROS_DOMAIN_ID=15; python3 -u ~/dock_test/batt_watch.py 10.8 2>&1 | tee -a ~/battwatch.log\""'
      ssh -o BatchMode=yes $H 'rm -f /tmp/nav_stop; tmux kill-session -t guard 2>/dev/null; tmux new-session -d -s guard "bash -c \"source /opt/ros/humble/setup.bash; export ROS_DOMAIN_ID=15; python3 -u ~/dock_test/nav_guard.py 7200 2>&1 | tee ~/guard.log\""; sleep 3; tail -1 ~/guard.log'
      $B start beat python3 -u $HERE/nav_beat.py
      $B start nav ros2 launch $HERE/nav_guarded.launch.py map:=$MAP
    else
      $B start nav ros2 launch tb3_nav nav.launch.py use_sim_time:=false map:=$MAP
    fi
    for i in $(seq 1 30); do [ "$(grep -c 'Managed nodes are active' $L/nav.log 2>/dev/null)" -ge 2 ] && break; sleep 2; done
    grep -q 'Managed nodes are active' $L/nav.log || echo "경고: NAV2 가 60초 안에 active 가 안 됨 → up.sh log nav"
    if [ "$GUARD" = 1 ]; then
      # HOME 정차 자리 ≈ dock.front 에서 앞으로 0.45m (12/22 실측 0.185,-0.170). locate 가 ±0.2m·±18° 안에서 지도에 맞춤
      DOCK=$(python3 -c "import yaml,os;print(*yaml.safe_load(open(os.path.realpath('$MAP').replace('.yaml','_rooms.yaml')))['dock']['front'])")
      read X Y A <<< $(python3 -c "import math;x,y,a=$(echo $DOCK | tr ' ' ',');print(x+.45*math.cos(a),y+.45*math.sin(a),a)")
      timeout -s INT 40 python3 $HERE/nav_once.py locate $X $Y $A || echo "경고: 위치 맞추기 실패 → RViz 2D Pose Estimate"
    fi
    # 관제 서버: robot_demo.yaml 이 다른 PC(서버 담당 PC)를 가리키면 그쪽을 쓰고, 이 PC 를 가리키거나 없으면 여기서 켠다
    URL=$(sed -n 's/^ *server_url: *\([^ #]*\).*/\1/p' "$DEMO_YAML" 2>/dev/null | tail -1); URL=${URL:-http://127.0.0.1:8080}
    case "$URL" in
      *127.0.0.1*|*localhost*) bash $REPO/tools/server/server.sh start || echo "!!! 관제 서버를 못 켬 → 로봇은 뜨지만 명령·화면이 안 됨 (bash tools/server/server.sh start)" ;;
      *) curl -sf -m 3 -o /dev/null "$URL/api/web/config" && echo "관제 서버: $URL" || echo "!!! 관제 서버 $URL 응답 없음 → 서버 PC 를 확인하세요" ;;
    esac
    HFOV=$(cat $HERE/real_overrides.yaml $HOME/tb3_demo/real_measure.yaml 2>/dev/null | sed -n 's/^ *camera_hfov: *\([0-9.]*\).*/\1/p' | tail -1)
    $B start vision ros2 launch tb3_vision vision.launch.py use_sim_time:=false image_topic:=$CAM_TOPIC compressed:=true imgsz:=${VISION_IMGSZ:-960} ${VISION_MODEL:+model:=$VISION_MODEL} ${HFOV:+camera_hfov:=$HFOV}
    [ -x $HOME/tb3_tools/mediamtx ] && $B start mtx $HOME/tb3_tools/mediamtx $HOME/tb3_tools/mediamtx.yml
    EXTRA=$HERE/real_overrides.yaml
    for f in $HOME/tb3_demo/real_measure.yaml $HOME/tb3_demo/real_map.yaml; do [ -f $f ] && EXTRA=$EXTRA,$f; done
    [ -f $HOME/tb3_demo/real_map.yaml ] || echo "참고: 실물 지도 설정 없음 → 시뮬 home-01 방 구역 사용 (bash tools/real/map.sh save)"
    [ "$GUARD" = 1 ] && EXTRA=$EXTRA,$HERE/demo_real.yaml
    [ -f "$DEMO_YAML" ] && EXTRA=$EXTRA,$DEMO_YAML || echo "참고: $DEMO_YAML 없음 → robot.yaml 의 server_url(이 PC 127.0.0.1) 사용"
    if [ "${VLM:-0}" = 1 ]; then
      bash $REPO/tools/vlm/serve.sh start && EXTRA=$EXTRA,$REPO/tools/vlm/vlm_on.yaml && touch $L/vlm.on || echo "경고: VLM 서버 실패 → 규칙만으로 진행"
    fi
    $B start robot ros2 launch tb3_core robot.launch.py use_sim_time:=false extra_params:=$EXTRA
    [ "${RVIZ:-true}" = true ] && rviz_up
    echo "준비 완료. RViz 에서 '2D Pose Estimate' 로 초기 위치가 맞는지 확인하세요. 로그: bash $0 log"
    ;;
  rviz)   [ -f $L/rviz.pid ] && $B stop rviz >/dev/null 2>&1; rviz_up ;;
  status) for n in $NAMES; do
            p=$L/$n.pid
            if [ -f $p ] && kill -0 $(cat $p) 2>/dev/null; then s=RUN; else s=--; fi
            printf "%-7s %-4s %s\n" $n $s "$(tail -n 1 $L/$n.log 2>/dev/null | cut -c1-110)"
          done
          bash $REPO/tools/server/server.sh status ;;
  log)    tail -n 40 -f $L/${2:-robot}.log ;;
  down)   for n in $NAMES; do [ -f $L/$n.pid ] && $B stop $n >/dev/null 2>&1; done
          [ -f $L/vlm.on ] && { bash $REPO/tools/vlm/serve.sh stop; rm -f $L/vlm.on; }
          [ -n "$H" ] && ssh -o BatchMode=yes -o ConnectTimeout=5 $H 'tmux kill-session -t guard 2>/dev/null' && echo "Pi 안전 중계기 끔"
          bash $REPO/tools/server/server.sh stop
          echo "노트북 쪽 정지 (Pi 브링업·카메라·배터리 감시는 그대로)" ;;
  *)      sed -n '2,19p' "$0" ;;
esac
