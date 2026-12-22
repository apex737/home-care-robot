# ---- 시연 PC ~/.bashrc 맨 끝에 붙여 넣기 (REPO 경로만 실제 클론 위치로) ----
REPO=$HOME/SSAFY_FINAL                     # git clone https://github.com/apex737/home-care-robot.git SSAFY_FINAL

[ ! -f /opt/ros/humble/setup.bash ] || source /opt/ros/humble/setup.bash
[ ! -f "$HOME/ros2_ws/install/setup.bash" ] || source "$HOME/ros2_ws/install/setup.bash"
cb() {
    cd "${1:-.}" || return
    colcon build --symlink-install && source install/setup.bash
}
export TURTLEBOT3_MODEL=waffle
export TB3_SERVER_TOKEN=dev-tb3-01-token  # 서버 담당 개발용 토큰 (서버 저장소 infra/db/init/02_seed.sql)
alias killgz="bash $REPO/tools/killgz.sh" # Gazebo/ROS 찌꺼기 정리 (killgz -n: 보기만)
