#!/bin/bash
# 리얼센스(D435i) 컬러 카메라를 Pi 에서 켜고 노트북에서 화면 보기.
#   bash tools/real/realsense.sh start   # Pi tmux 'camera' 에서 켬 (이미 켜져 있으면 그대로)
#   bash tools/real/realsense.sh view    # 노트북에 화면 창 (rs_view.py, 압축 영상)
#   bash tools/real/realsense.sh up      # start + view
#   bash tools/real/realsense.sh stop    # 화면 창과 Pi 카메라 끄기
# 640x480 컬러만, 초당 6장 (15장이면 Wi-Fi 부담이 라파캠의 3배). 도메인 15 (Pi 기본 37 과 다름)
# 영상을 받는 프로그램마다 Wi-Fi 로 한 벌씩 더 간다 → 주행 중에는 화면 창을 끄는 것이 좋다.
R=$(cd "$(dirname "$0")/../.." && pwd); H=${PI_HOST:-$(cat ~/tb3_demo/pi_host 2>/dev/null)}
[ -n "$H" ] || { echo "로봇 주소 없음: ~/tb3_demo/pi_host 에 계정@주소"; exit 1; }
FPS=${FPS:-6}; T=/camera/camera/color/image_raw/compressed
export ROS_DOMAIN_ID=15 TB3_SIM_OUT=${TB3_REAL_OUT:-$HOME/tb3_real_out}; B="bash $R/tools/sim/bg.sh"
start() {
  ssh -o BatchMode=yes -o ConnectTimeout=8 $H "tmux has-session -t camera 2>/dev/null && { echo 'Pi 카메라 이미 켜져 있음'; exit 0; }
    pgrep -f '^/opt/ros/humble/lib/realsense2_camera/realsense2_camera_node' >/dev/null && { echo '다른 리얼센스 프로그램이 장치를 쓰는 중 → 끄고 다시'; exit 1; }
    printf '".camera.color.image_raw.jpeg_quality": ${QUALITY:-60}\\n' > ~/rs_quality.yaml
    tmux new-session -d -s camera 'source /opt/ros/humble/setup.bash && export ROS_DOMAIN_ID=15 && ros2 launch realsense2_camera rs_launch.py config_file:=\$HOME/rs_quality.yaml enable_color:=true rgb_camera.color_profile:=640,480,$FPS enable_depth:=false enable_infra1:=false enable_infra2:=false enable_sync:=false align_depth.enable:=false pointcloud.enable:=false enable_gyro:=false enable_accel:=false initial_reset:=true 2>&1 | tee ~/camera.log'
    for i in \$(seq 1 20); do grep -q 'RealSense Node Is Up' ~/camera.log 2>/dev/null && { echo 'Pi 카메라 켜짐'; exit 0; }; sleep 1; done; echo '20초 안에 안 켜짐 → Pi 의 ~/camera.log'; exit 1"
}
view() { source /opt/ros/humble/setup.bash; $B start rs_view python3 $R/tools/real/rs_view.py $T; }
case "$1" in
  start) start ;;
  view)  view ;;
  up)    start && view ;;
  stop)  $B stop rs_view; ssh -o BatchMode=yes $H 'tmux kill-session -t camera 2>/dev/null; echo "Pi 카메라 끔"' ;;
  *)     sed -n '2,8p' "$0" ;;
esac
