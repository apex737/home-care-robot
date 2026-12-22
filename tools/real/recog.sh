#!/bin/bash
# 실물 인식 실험 (리얼센스). 로봇이 HOME 에 도킹한 채로 시작한다.
#
#   bash tools/real/recog.sh up            # Pi 확인 → 안전 중계기 → NAV2(AMCL) → 위치 맞춤 → 비전(960) → VLM 서버
#   bash tools/real/recog.sh go X Y YAW    # 한 지점으로 이동 (보는 자리)
#   bash tools/real/recog.sh test 경우 [메모]   # 15초 기록 + VLM 3번. 경우: fall bed stand empty
#   bash tools/real/recog.sh home          # HOME 앞으로 돌아와 도킹 (dock_test.sh)
#   bash tools/real/recog.sh down          # 노트북 쪽 nav·vision·VLM 끄기, Pi 의 안전 중계기 끄기 (bringup·카메라는 둠)
#
# 지점은 logs/recog/plan_1222.md 참고. 로그: ~/tb3_real_out/ros_logs/{nav,vision}.log, 결과: logs/recog/<시각>_<경우>/
HERE=$(cd "$(dirname "$0")" && pwd); REPO=$(cd "$HERE/../.." && pwd); cd $REPO
source /opt/ros/humble/setup.bash; source ~/ros2_ws/install/setup.bash; export ROS_DOMAIN_ID=15
export TB3_SIM_OUT=${TB3_REAL_OUT:-$HOME/tb3_real_out}; L=$TB3_SIM_OUT/ros_logs; mkdir -p $L
B="bash $REPO/tools/sim/bg.sh"; H=$(cat ~/tb3_demo/pi_host)
CAM=$(sed -n 's/^ *camera_topic: *\([^ #]*\).*/\1/p' $HERE/real_overrides.yaml | head -1)
HFOV=$(sed -n 's/^ *camera_hfov: *\([0-9.]*\).*/\1/p' $HERE/real_overrides.yaml | head -1)
DOCK=$(python3 -c "import yaml,os;print(*yaml.safe_load(open(os.path.realpath(os.path.expanduser('~/maps/current.yaml')).replace('.yaml','_rooms.yaml')))['dock']['front'])")

case "$1" in
  up)
    ssh -o BatchMode=yes -o ConnectTimeout=5 $H 'tmux ls 2>/dev/null' | grep -q '^bringup' || { echo "Pi bringup 이 안 떠 있음 → 먼저 브링업"; exit 1; }
    ssh -o BatchMode=yes $H 'tmux ls 2>/dev/null' | grep -q '^camera' || { echo "리얼센스가 안 떠 있음 → bash tools/real/realsense.sh start"; exit 1; }
    for n in nav vision; do [ -f $L/$n.pid ] && kill -0 $(cat $L/$n.pid) 2>/dev/null && { echo "$n 이 이미 떠 있음 → bash $0 down 먼저"; exit 1; }; done
    scp -q $HERE/nav_guard.py $HERE/cam_small.py $HERE/batt_watch.py $H:~/dock_test/
    # 배터리(5초 중앙값 10.8V)·모터 보드 오류 감시 → /tmp/nav_stop. 기록 Pi ~/batt_log/<날짜>.csv
    ssh -o BatchMode=yes $H 'tmux has-session -t battwatch 2>/dev/null || tmux new-session -d -s battwatch "bash -c \"source /opt/ros/humble/setup.bash; export ROS_DOMAIN_ID=15; python3 -u ~/dock_test/batt_watch.py 10.8 2>&1 | tee -a ~/battwatch.log\""'
    # 카메라 품질은 realsense.sh start 가 켤 때 60 으로 줌 (cam_small.py 재압축기는 그게 안 될 때만)
    ssh -o BatchMode=yes $H 'tmux kill-session -t guard 2>/dev/null; tmux new-session -d -s guard "bash -c \"source /opt/ros/humble/setup.bash; export ROS_DOMAIN_ID=15; python3 -u ~/dock_test/nav_guard.py 3600 2>&1 | tee ~/guard.log\""; sleep 3; tail -2 ~/guard.log'
    rm -f $L/{nav,vision}.log
    $B start nav ros2 launch $HERE/nav_guarded.launch.py map:=$HOME/maps/current.yaml
    for i in $(seq 1 30); do [ "$(grep -c 'Managed nodes are active' $L/nav.log 2>/dev/null)" -ge 2 ] && break; sleep 2; done
    grep -q 'Managed nodes are active' $L/nav.log || { echo "NAV2 가 60초 안에 active 가 안 됨 → $L/nav.log"; exit 1; }
    # HOME 도킹 자리(정차 0.20m) ≈ dock.front 에서 앞으로 약 0.45m (12/22 실측 0.185,-0.170). locate 가 ±0.2m·±18° 안에서 지도에 맞춤
    read X Y A <<< $(python3 -c "import math;x,y,a=$(echo $DOCK | tr ' ' ',');print(x+.45*math.cos(a),y+.45*math.sin(a),a)")
    timeout -s INT 40 python3 $HERE/nav_once.py locate $X $Y $A || exit 1
    $B start vision ros2 launch tb3_vision vision.launch.py use_sim_time:=false image_topic:=$CAM compressed:=true imgsz:=${VISION_IMGSZ:-960} camera_hfov:=$HFOV
    bash $REPO/tools/vlm/serve.sh start || echo "경고: VLM 서버 실패 → test 는 --vlm 없이 YOLO 만"
    for i in $(seq 1 40); do timeout 3 ros2 topic echo --once /person_observation >/dev/null 2>&1 && break; sleep 1; done
    echo "준비 완료. 다음: bash $0 go X Y YAW → bash $0 test 경우 메모"
    ;;
  go)   shift; timeout -s INT 90 python3 $HERE/nav_once.py go "$@" 75 ;;
  test) shift; c=$1; shift; timeout -k 2 70 python3 $HERE/recog_test.py $c "$*" --vlm ;;
  home)
    read X Y A <<< "$DOCK"
    timeout -s INT 90 python3 $HERE/nav_once.py go $X $Y $A 75 || exit 1
    # 도킹 시험은 /cmd_vel 을 직접 내므로 Pi 안전 중계기를 끄고 한다 (다른 발행자가 있으면 시작 안 함). 다시 다니려면 up
    ssh -o BatchMode=yes $H 'tmux kill-session -t guard 2>/dev/null'; sleep 2
    bash $HERE/dock_test.sh --go
    ;;
  down)
    for n in vision nav; do $B stop $n 2>/dev/null; done
    bash $REPO/tools/vlm/serve.sh stop
    ssh -o BatchMode=yes -o ConnectTimeout=5 $H 'tmux kill-session -t guard 2>/dev/null; echo 안전 중계기 끔'
    ;;
  *) sed -n 2,11p $0 ;;
esac
