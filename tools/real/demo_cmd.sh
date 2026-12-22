#!/bin/bash
# 실물 시연 진행 (up.sh GUARD=1 로 띄운 뒤). Mock 서버로 명령을 넣고, 장면마다 화면 녹화.
#   bash tools/real/demo_cmd.sh rec 이름   # 녹화 시작 (logs/video/<시각>_<이름>_screen.mp4: 판정 화면 + 지도)
#   bash tools/real/demo_cmd.sh med        # 복약 배달 (서 있는 사람 앞 5cm → 15초 → 물러남 → HOME)
#   bash tools/real/demo_cmd.sh check      # 활동 미감지 출동 (거실 → 침실 둘러보기 → 사람 확인)
#   bash tools/real/demo_cmd.sh end        # 응급 해제 → HOME 도킹
#   bash tools/real/demo_cmd.sh stop       # 녹화 정지
#   bash tools/real/demo_cmd.sh st         # 지금 상태 한 줄
HERE=$(cd "$(dirname "$0")" && pwd); REPO=$(cd "$HERE/../.." && pwd)
source /opt/ros/humble/setup.bash; source ~/ros2_ws/install/setup.bash; export ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-15}
B="bash $REPO/tools/sim/bg.sh"; export TB3_SIM_OUT=$HOME/tb3_real_out
post() { curl -s -X POST -H 'Content-Type: application/json' -d "$1" http://127.0.0.1:8080/mock/command; echo; }
case "$1" in
  rec)   rm -f /tmp/demo_rec_stop; mkdir -p $REPO/logs/video
         $B start rec python3 -u $HERE/demo_rec.py $REPO/logs/video/$(date +%H%M%S)_${2:-demo}_screen.mp4 --sec 900 ;;
  stop)  touch /tmp/demo_rec_stop; sleep 3; $B stop rec >/dev/null 2>&1; ls -t $REPO/logs/video/*_screen.mp4 | head -1 ;;
  med)   post '{"command": "deliver_medication", "ttl": 30}' ;;
  check) post '{"command": "check_resident", "ttl": 30}' ;;
  end)   post '{"command": "end_emergency", "ttl": 30}' ;;
  st)    curl -s http://127.0.0.1:8080/mock/status | python3 -c "
import json,sys; h=json.load(sys.stdin)['last_heartbeat'] or {}
print({k:h.get(k) for k in ('mode','room','pose','medication','emergency','battery')})" ;;
  *)     sed -n '2,9p' "$0" ;;
esac
