# 약품 제어기 (SO-ARM → 컨베이어 → D435i → Dobot → 터틀봇 바구니)

서버에서 job을 받아 장비 4개를 순서대로 움직이고 단계마다 보고하는 Python 프로세스 하나.
명세: 「약품 제어기 인터페이스 및 기능 정리 (SO-ARM 작업 전달용)」 2026-12-21.

```
medication/
├─ controller/
│  ├─ main.py            heartbeat 루프(2초), job 수신·중복 거르기, 상태 idle/running/waiting_robot/error
│  ├─ api_client.py      서버 API 2개, 토큰, job-events backoff 재시도
│  ├─ job_runner.py      품목·개수마다 picking → conveying → arrived → placing, 끝나면 done
│  ├─ adapters/          base(인터페이스) · mock · soarm_real · conveyor_tcp · dobot_real · factory
│  ├─ drivers/           dobot_magician.py (pyserial, 팀원 dobot_usb.py 프로토콜 기반)
│  ├─ soarm_lib/         SO-ARM 모터 제어 (so101-mobile-pick v2의 arm.py·feetech_bus.py)
│  ├─ vision/            d435i_hsv.py (깊이로 유무, HSV로 종류)
│  ├─ config/            devices.yaml, soarm_poses.yaml, dobot_poses.yaml, soarm/(새 팔 보정)
│  ├─ tools/             fake_server · test_conveyor · test_camera · test_dobot · test_soarm
│  │                     measure_pose (자세 저장) · soarm_calibrate (새 팔 min/max)
│  └─ sample_job.json
├─ conveyor-rp5/
│  └─ conveyor_server.py RP5 TCP 서버 (start/stop/status/ping, watchdog)
└─ robodk/               RoboDK 시뮬레이션: build_scene.py, demo_cycle.py, README.md
```

## 설치

노트북:
```bash
cd ~/Projects/homecare/medication
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
sudo usermod -aG dialout $USER     # 한 번만, 다시 로그인 (Dobot·SO-ARM 직렬 포트)
```
RP5 (컨베이어): `conveyor-rp5/conveyor_server.py`만 복사. 기존 `conveyer_fixed.py`가 돌던 환경 그대로(gpiod).

아래 명령은 모두 `controller/` 폴더에서 실행한다: `cd ~/Projects/homecare/medication/controller`

## 장비별 mock / real
`config/devices.yaml`
```yaml
adapter: mock          # 기본
adapters: {soarm: mock, conveyor: real, camera: real, dobot: real}   # 장비마다 덮어쓰기
```
SO-ARM이 없는 날은 `soarm: mock`으로 두고 약을 컨베이어 시작점에 손으로 놓으면 된다.

## 1. HW 없이 전체 흐름 (지금 바로)
```bash
python main.py --adapter mock --once --job sample_job.json     # 서버 없이 한 사이클
```
가짜 서버로 서버 연동까지:
```bash
python tools/fake_server.py --port 8080 --token dev-med-01-token  # 터미널 1 (homecare 서버는 꺼 두기)
# devices.yaml server.url 은 이미 localhost:8080
python main.py --adapter mock                                   # 터미널 2
```
터미널 1에서: `job A1 MED_A 2` (발행) · `dock off` / `dock on` · `abort` · `s`.
터미널 2에서: 실패하면 상태가 error → 정리 후 `r` + Enter로 리셋. `s` 상태, `q` 종료.

## 2. 컨베이어 (RP5)
```bash
# RP5
python3 conveyor_server.py                  # 0.0.0.0:9000.  노트북에서 GPIO 없이 시험: --dry-run
# 노트북 (devices.yaml conveyor.host = RP5 주소)
python tools/test_conveyor.py status
python tools/test_conveyor.py run 3         # 3초 돌리고 정지
```
안전: 돌고 있을 때 2초간 메시지가 없으면(제어기 종료·와이파이 끊김) 스스로 정지, start한 연결이 끊겨도 정지, 최대 60초.
방향이 반대면 `conveyor_server.py`의 `DIRECTION = 1`.

## 3. D435i (컨베이어 끝단)
```bash
python tools/test_camera.py
```
1. 마우스로 끝단(Dobot이 집을 자리) 주변을 드래그 → ROI
2. 끝단을 비운 상태에서 `b` → 빈 벨트 깊이 기준 → `s` 저장 (`config/camera_calib.yaml`, `config/belt_ref.npy`)
3. 약을 올려 놓고 클릭 → HSV 값 출력 → `devices.yaml camera.hsv`의 약별 범위 수정 (H 0~179, 빨강은 두 범위)
4. `c` → check_end 결과. 화면 위에 실시간 판정, 빨간 픽셀 = 물체로 본 곳

판정: 빈 벨트보다 0.8~4.5cm 높은 픽셀 = 약 (Dobot 흡착 헤드처럼 더 높은 것은 무시) → 그중 어느 약 색이 많은지.
컨베이어는 카메라가 끝단에서 약을 보면 멈춘다 (`conveyor.stop_on_camera`). 카메라 없이 하려면 `false` + `time_based_run_s`.
```bash
python tools/test_conveyor.py to-end        # 약을 시작점에 놓고: 끝단에서 멈추는지 + 판별
```

## 4. Dobot
```bash
python tools/test_dobot.py status                     # 좌표·알람·흡착 (안 움직임)
python tools/measure_pose.py dobot                    # 팔뚝 잠금 해제 버튼 누르고 손으로 옮겨 저장
#   home, conveyor_end(흡착컵이 약 윗면에 닿는 높이), basket(바구니 안 놓는 높이), via_to_basket(선택)
python tools/test_dobot.py goto conveyor_end          # 저장 자세 '위(lift 50mm)'까지만 → 위치 확인
python tools/test_dobot.py pick                       # 끝단 집기
python tools/test_dobot.py place                      # 바구니에 놓고 홈
python tools/test_dobot.py cycle
```
- 알람이 있으면 움직이지 않고 자동으로 지우지 않는다. 응답이 없으면 같은 명령을 다시 보내지 않는다(팀원 코드 원칙).
- `stop()`/Ctrl+C는 큐 정지만 하고 흡착은 유지(약이 떨어지지 않게).
- `devices.yaml dobot.workspace_mm` 밖의 목표는 거부. 바구니가 밖이면 범위를 넓힌다.
- 흡착은 실제로 잡았는지 알 수 없어서, 집은 뒤 D435i로 끝단이 비었는지 확인 → 그대로면 `dobot_grasp_failed`.
- 하드웨어 호밍(리밋까지 움직임)은 `test_dobot.py firmware-home --execute`로만.

## 5. 새 SO-ARM (12/22)
같은 기종이지만 모터 기준값이 달라서 보정부터. **모터 EEPROM은 읽기만 하고 쓰지 않는다.**
```bash
python tools/soarm_calibrate.py                  # 모터 6개 확인 → 영점 읽기 → 손으로 관절 끝까지 → 그리퍼 방향
python tools/measure_pose.py soarm               # home, slots.A1.above/grasp, slots.A2.above/grasp,
                                                 # conveyor_drop.above/release
python tools/test_soarm.py --goto slots.A1.above # 자세 하나씩 확인
python tools/test_soarm.py -n 10                 # connect → home → A1 집기 → 컨베이어 놓기 → home, 10회
```
- 보정 파일: `config/soarm/med_follower_arm.json` (이전 팔 `my_follower_arm.json`과 다른 이름).
  연결할 때 모터 영점이 이 파일과 다르면 거부 → 다른 팔 파일을 잘못 쓰는 일을 막는다.
- 슬롯에 약이 항상 같은 자리에 놓이게 틀(지그)을 두면 자세 재생만으로 집을 수 있다.
- 빈손(그리퍼가 끝까지 닫힘)이면 `soarm_grasp_failed`. 시간 제한(`soarm.timeout_s`)을 넘으면 그 자리 정지 → `soarm_error`.
- 실제 시간을 재서 `timeout_s`를 맞춘다.

## 6. 전체
```bash
python main.py --once --job sample_job.json --ask-dock     # 서버 없이, Dobot 적재 직전에 Enter
python main.py                                              # 서버 연동 (devices.yaml server)
```

### homecare 서버와 연결
`devices.yaml`의 `server`는 같은 노트북의 homecare 서버(`http://localhost:8080`, 토큰 `dev-med-01-token`)로 맞춰 두었다.
서버가 다른 PC면 `python main.py --server http://<서버IP>:8080`.
1. 서버·관제 화면·터틀봇(또는 `mock-robot/mock_robot.py`)을 먼저 켠다. 서버는 터틀봇이 HOME 에 있을 때만 job 을 준다.
2. `python main.py` → 관제 화면 약품 패널에 "연결됨 · 대기"와 장비 4개가 보이면 준비 완료.
3. 관제 화면에서 약 **지금 실행** → 단계가 패널에 표시되고, `done` 뒤 서버가 터틀봇에 복약 배달 명령을 보낸다.
4. 관제 화면 **중단** = heartbeat `abort_job_id`. 실패·중단 뒤에는 이 터미널에서 `r` + Enter.

장비 없이 서버 연동만 시험: `python main.py --adapter mock --no-home`.

## 7. RoboDK 시뮬레이션
`robodk/README.md`. 요약: `pip install robodk` → RoboDK에서 Dobot·SO-101 추가 → `python robodk/build_scene.py`
→ 프레임 배치·타깃 교시 → `python robodk/demo_cycle.py` (단독) 또는 `python controller/main.py --adapter robodk` (제어기 연결).

## 명세에서 정한 가정 (서버 담당에게 공유)
- 중단: 진행 중인 동작을 끝낸 뒤, 다음 단계 이름으로 `status: "aborted"`, `error.code: "aborted"` 를 보낸다.
- job 형식이 틀리면(슬롯 자세 없음 등) 동작 없이 `picking/failed`, `error.code: "invalid_job"`.
- 컨베이어를 돌리기 전에 끝단에 이미 무언가 보이면 `conveying/failed`, `conveyor_error`.
- Dobot이 집은 뒤 바구니로 가기 직전에 적재 가능이 false로 바뀌면 `placing/failed robot_not_ready` (약은 Dobot이 흡착한 채 정지).
- Dobot 자세는 `devices.yaml`이 아니라 `config/dobot_poses.yaml` (measure_pose가 저장하기 쉽게).
- SO-ARM 제어 방식: LeRobot이 아니라 자체 모터 통신(같은 SDK). 블록은 **손목 카메라로 찾아** 집고(`medication_id` → 블록 색, `devices.yaml soarm.colors`), 컨베이어에는 저장한 자세로 놓는다.
  `storage_slot`은 허용 목록(`soarm.slots`) 확인·기록용이고 위치를 정하지 않는다.
- SO-ARM이 블록을 못 찾거나 못 잡으면 `picking/failed soarm_grasp_failed`, 팔이 닿지 않는 위치면 `soarm_error`.
- 단계 보고의 `detail`에 걸린 시간(`seconds`)을 싣는다.
