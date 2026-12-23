# 시연 PC 준비 (듀얼부팅 Ubuntu 22.04)

코드는 git(`https://github.com/apex737/home-care-robot`)에서 받고, **git에 없는 파일만** 이 묶음에 들어 있습니다.

## 이 묶음에 든 것

| 파일 | 놓을 곳 | 쓰임 |
|--------|--------|--------|
| `tb3_models/yolo26m-pose.pt` | `~/tb3_models/` | 사람 자세 인식 모델 (기본) |
| `tb3_models/yolo26x-pose.pt` | `~/tb3_models/` | 더 큰 모델 (정확도 우선일 때 `vision.yaml`의 `model`만 바꿈) |
| `tb3_tools/mediamtx`, `mediamtx.yml` | `~/tb3_tools/` | 영상 중계 서버. 로봇 영상을 관제 화면에 WebRTC로 보냄 (API :9997 켜 둔 설정) |
| `tb3_tools/ffmpeg` | `~/tb3_tools/` | 카메라 영상을 H.264로 압축해 MediaMTX로 보냄 (정적 빌드, libx264 포함) |
| `robot_demo.yaml` | `~/tb3_demo/` | 시연용 로봇 설정: 서버 주소, 평소 HOME 대기 |
| `bashrc_snippet.sh` | `~/.bashrc` 끝에 붙여 넣기 | ROS 환경, 빌드 함수 `cb`, 서버 토큰, `killgz` |
| `SHA256SUMS.txt` | — | 옮긴 뒤 파일이 깨지지 않았는지 확인용 |

> 모델(`*.pt`)과 실행 파일(`ffmpeg`, `mediamtx`)은 git 에 올리지 않는다 (ffmpeg 가 GitHub 파일 한도 100MB 를 넘음). 저장소만 받으면 이 파일들이 없으니, 묶음 zip 으로 따로 받는다.

## 설치 순서

```bash
# 0. 묶음 풀기 (Downloads 에 받았다고 가정)
cd ~/Downloads && unzip tb3_demo_pc_files.zip && cd tb3_demo_pc_files
sha256sum -c SHA256SUMS.txt                       # 모두 OK 여야 함

# 1. 파일 놓기
mkdir -p ~/tb3_models ~/tb3_tools ~/tb3_demo
cp tb3_models/*.pt ~/tb3_models/
cp tb3_tools/* ~/tb3_tools/ && chmod +x ~/tb3_tools/mediamtx ~/tb3_tools/ffmpeg
cp robot_demo.yaml ~/tb3_demo/
cat bashrc_snippet.sh >> ~/.bashrc                # REPO 경로 확인 후 새 터미널

# 2. 코드 받기와 ROS 작업 공간 연결
git clone https://github.com/apex737/home-care-robot.git ~/SSAFY_FINAL
mkdir -p ~/ros2_ws && ln -s ~/SSAFY_FINAL/ros2_ws/src ~/ros2_ws/src
cd ~/ros2_ws && colcon build --symlink-install

# 3. 파이썬 패키지 (사용자 설치, numpy 는 2 미만)
pip3 install --user "numpy<2" requests opencv-python==4.11.0.86 ultralytics==8.4.234
pip3 install --user torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cu124

# 4. 방화벽: 관제 PC 가 영상을 볼 수 있게 (ufw 가 켜져 있을 때만)
sudo ufw allow 8889/tcp    # WebRTC 시청 페이지
sudo ufw allow 8189/udp    # WebRTC 영상 데이터

# 5. robot_demo.yaml 의 SERVER_IP 를 서버 담당이 알려 준 IP 로 바꾸기
#    관제 서버도 이 PC 에서 돌리면 127.0.0.1 로 적고: bash ~/SSAFY_FINAL/tools/server/server.sh install && bash ~/SSAFY_FINAL/tools/server/server.sh start
```

## 확인

```bash
nvidia-smi                                                  # GPU 드라이버
python3 -c "import torch; print(torch.cuda.is_available())" # True
~/tb3_tools/ffmpeg -version | head -1
ros2 pkg list | grep -E "^tb3_|turtlebot3|nav2_bringup|slam_toolbox"
```

- ROS 2 Humble, Gazebo 11, `turtlebot3*`, `nav2*`, `slam_toolbox`는 apt로 설치해 두어야 합니다(이 묶음에는 없음).
- 시뮬레이션으로 먼저 확인: `DEMO_IDLE=dock bash ~/SSAFY_FINAL/tools/sim/demo.sh up`
- 관제 화면 영상 주소: `http://<이 PC의 IP>:8889/<stream_id>` (`hostname -I`로 IP 확인)

## 넣지 않은 것

- `~/.tb3/` (응급 이어 가기 기록·전송 대기열·사고 번호): 시연 PC에서 새로 시작합니다.
  - **주의**: 같은 날 WSL 쪽과 시연 PC가 **같은 서버**에 붙으면 사고 번호(`evt-날짜-0001`)가 겹쳐 서버가 409로 거절합니다. 그럴 때는 WSL의 `~/.tb3/event_ids.json`을 시연 PC의 같은 자리로 복사하고 시작하세요.
- 3D 프린팅 원본, 시험 사진, 발표 영상: 시연에 필요 없습니다.
