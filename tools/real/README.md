# 실물 로봇 디버깅 도구 (Sim2Real)

시뮬 도구는 `tools/sim/`, 실물용은 여기. 노트북(시연 PC) 쪽에서 돌린다. Pi 쪽(turtlebot3 bringup, 카메라, `tb3_pi`)은 먼저 띄워 둔다.

## sim2real 흐름

| 단계 | 도구 |
|------|------|
| 1. 부착 센서 연동 확인 | `sensors.sh` (스피커·LED·라이다 방향·카메라 한 장 + HOME 마커·카메라 실측값) + `preflight.sh` |
| 2. 실물 맵 제작 | `map.sh start` → `teleop` → `save` → `points` 로 방 구역 파일 고치기 |
| 3. 간극 디버깅 | `preflight.sh`, `bag.sh`, `debug.rviz` |
| 4. 시연 | `up.sh up` (1·2단계 결과를 자동으로 덮어 씀) |

| 파일 | 하는 일 |
|------|---------|
| `sensors.sh` | Pi 장치 연동을 단계별 OK/FAIL 로: 스피커 클립 2개 재생(들렸나?), 녹화 LED 켜기·끄기, 라이다 정면 방향(손을 20cm 앞에), 카메라 한 장 저장 + HOME ArUco 마커 거리, 카메라 장착 실측값 입력 → `~/tb3_demo/real_measure.yaml` |
| `map.sh` | `start`(SLAM + RViz), `teleop`, `save <이름>`(→ `~/maps/`, 방 구역 틀, up.sh 기본 지도로), `points`(RViz 클릭 좌표 출력), `use <이름>`, `stop` |
| `preflight.sh` | 띄우기 전 점검. ROS_DOMAIN_ID·토큰·모델·GPU·NTP, Pi 토픽 주기(/scan /odom /imu /battery_state 카메라 /tf), 발행자 중복(같은 도메인의 다른 로봇), TF(odom→base_footprint→base_scan, map→odom), Pi↔노트북 시계 차이(메시지 stamp 기준), 서버 연결과 서버 시계. FAIL 이 하나라도 있으면 종료 코드 1 |
| `up.sh` | 점검 → NAV2(use_sim_time false) → 비전(압축 카메라) → MediaMTX → 로봇 노드 → RViz. `status`, `log <이름>`, `down` |
| `real_overrides.yaml` | robot.yaml 위에 덮는 실물 값: 압축 카메라 토픽, 스트림 compressed, 배터리 토픽. 그 뒤에 `~/tb3_demo/robot_demo.yaml`(server_url 등)이 덮임 |
| `bag.sh` | `record`(노트북에 기록), `list`, `play`, `vision`(카메라만 재생해 비전 다시 돌리기), `rviz`(재생 + 디버그 화면). 재생은 ROS_DOMAIN_ID 99 에서 해 로봇과 섞이지 않음 |
| `debug.rviz` | nav2 기본 화면 + 비전 판정 영상, 카메라 원본, 가상 장애물(사람 추정 위치) |

## 시연 당일 순서

```bash
# 12/21 처음 한 번
bash tools/real/sensors.sh                   # 장치 연동 + 카메라 실측값
bash tools/real/map.sh start                 # SLAM + RViz + 운전 창(Enter 로 시작) + HOME 마커 위치 기록. 마커 앞 30cm 에서 출발
bash tools/real/map.sh mark med              # 로봇을 그 자리에 세우고 기록 (living | bedroom | med)
bash tools/real/map.sh save real-home        # 마커 앞에 돌아와 5초 멈춘 뒤. dock.front 는 자동, 방 경계·침대는 ~/maps/real-home_rooms.yaml 에서
# 매번
bash tools/real/preflight.sh                 # PI_HOST=ubuntu@<Pi IP> 를 주면 Pi 시계·도메인도 ssh 로 확인
bash tools/real/up.sh up                     # ~/maps/current.yaml, real_measure.yaml, real_map.yaml 자동 사용
bash tools/real/bag.sh record rehearsal1     # 다른 터미널, 리허설 기록
```

## 12/21 실물에서 확인한 것

- **카메라는 Pi 에서 `start_camera.sh` 로 켠다.** 기본 30fps 로 켜면 Wi-Fi 가 막혀 `/scan` 까지 끊긴다.
- **라이다 점 개수**가 398~400 개로 바뀌어 slam_toolbox 가 약 76% 를 버린다 → `scan_fix.py` 가 400 개로 고정한 `/scan_fixed` 를 SLAM 에 준다.
- **카펫 후진은 미끄러진다**: 60cm 후진에 옆으로 약 5cm 밀렸는데 오도메트리는 0.1cm 로 기록. 지도는 전진 위주로.
- **카메라 보정**: `calib_collect.py`(Pi 에서 실행, 로봇이 움직임) → `calib_solve.py`(노트북). 결과는 `real_overrides.yaml` 의 camera_* 값. 카메라가 라이다 기준 오른쪽으로 3.6° 틀어져 있다.
- 중간 파일은 모두 `logs/` 에 (git 제외).

## 자주 나는 문제와 점검 항목

- **토픽 없음**: Pi 와 ROS_DOMAIN_ID·RMW 가 다르거나, 공유기가 멀티캐스트를 막음.
- **시계 FAIL**: AMCL·costmap 이 `extrapolation into the future` 로 멈춘다. 두 PC 모두 NTP(chrony) 동기화.
- **/clock WARN**: 같은 도메인에 Gazebo 가 켜져 있음. `killgz` 후 다시.
- **/scan 발행자 2개**: 같은 교실의 다른 팀 로봇이 같은 도메인. ROS_DOMAIN_ID 를 바꾼다.
- **서버 시계 FAIL**: 명령의 `expires_at` 판정이 틀어진다(1분 넘으면 전부 만료).
