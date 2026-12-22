#!/bin/bash
# 카메라 장착 보정 한 번에: calib_collect.py 를 Pi 에서 돌려 찍고(로봇이 움직임) → 노트북으로 가져와 calib_solve.py 로 계산.
#   bash tools/real/calib.sh BOTTOM            # 점검만 (움직이지 않음)
#   bash tools/real/calib.sh BOTTOM --go       # 촬영 + 계산
# BOTTOM: 바닥 → HOME 마커 검은 사각형 아랫변 높이 (m). 마커는 DICT_4X4_50 ID 0, 검은 사각형 SIZE=0.10 (기본)
# 시작 자리: 마커 정면 0.45~0.6m (도킹 시작 자리와 같음). 뒤로 BACK=0.5m 까지 물러나며 찍는다 (뒤 공간 필요)
# 결과는 logs/calib/<시각>/ 에 남고 설정 파일은 고치지 않는다 → 값을 확인한 뒤 real_overrides.yaml 의 camera_* 에 옮긴다
R=$(cd "$(dirname "$0")/../.." && pwd); H=${PI_HOST:-$(cat ~/tb3_demo/pi_host 2>/dev/null)}; O="-o BatchMode=yes -o ConnectTimeout=8"
[ -n "$H" ] || { echo "로봇 주소 없음: ~/tb3_demo/pi_host"; exit 1; }
B=$1; shift; [ -n "$B" ] || { sed -n '2,7p' "$0"; exit 1; }
W=$R/logs/calib/$(date +%H%M%S); mkdir -p "$W"
ssh $O $H 'mkdir -p ~/calib; rm -rf ~/calib/run; rm -f /tmp/calib_stop' && scp -q $O $R/tools/real/calib_collect.py $H:calib/ || exit 1
trap 'ssh $O $H "touch /tmp/calib_stop"' INT TERM
ssh $O $H "source /opt/ros/humble/setup.bash; export ROS_DOMAIN_ID=15; exec python3 -u ~/calib/calib_collect.py --out ~/calib/run --back ${BACK:-0.5} $*" | tee "$W/collect.txt"; rc=${PIPESTATUS[0]}
[ $rc = 0 ] && [[ " $* " == *" --go "* ]] || { echo "기록: $W"; exit $rc; }
scp -q -r $O "$H:calib/run/*" "$W/" && python3 $R/tools/real/calib_solve.py "$W" --width ${SIZE:-0.10} --height ${SIZE:-0.10} --bottom $B | tee "$W/solve.txt"
echo "기록: $W"
