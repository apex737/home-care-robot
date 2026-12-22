# RoboDK 시뮬레이션 (SO-101 → 컨베이어 → Dobot → 바구니)

두 가지로 쓴다.
- **단독 시연**: `python robodk/demo_cycle.py` — RoboDK 안에서 한 사이클(또는 반복). 발표 영상용.
- **제어기 연결**: `python controller/main.py --adapter robodk` — 실제 장비 대신 RoboDK가 움직이고,
  서버 heartbeat·job 수신·단계 보고는 실제와 똑같다. 장비별로 섞을 수도 있다 (`devices.yaml adapters`).

어댑터: `controller/adapters/robodk_sim.py`. 규칙은 실제와 같다 — 빈손이면 `soarm_grasp_failed`/`dobot_grasp_failed`,
끝단이 비어 있지 않으면 컨베이어를 돌리지 않음, 재시도 없음. 카메라는 끝단 프레임 근처 약 물체의 이름으로 판정.

## 0. 설치
```bash
cd ~/Projects/medication && source .venv/bin/activate
pip install robodk scipy
```
RoboDK 프로그램이 열려 있어야 한다.

## 0. 한 번에 실행 (권장)
```bash
python robodk/run_sim.py                # 새 스테이션 → 로봇 파일 불러오기 → 배치·초기화 → 한 사이클
python robodk/run_sim.py --loop 3       # 반복
python robodk/run_sim.py --init-only    # 초기화까지만
```
RoboDK에서 손으로 열 것 없음. 로봇 파일은 `robodk/models/`:
- `Dobot-Magician.robot` (라이브러리 파일)
- `SO101.robot` — 없으면 `devices.yaml`의 `robodk.so101_urdf` 로 자동 생성 (`make_so101_robot.py`)

배치는 `robodk.layout`, 실행할 때마다 새 스테이션 `medication_sim`을 만든다 (`--keep-station`이면 지금 스테이션에서).
아래 1~2는 손으로 하던 예전 방식.

## 1. 스테이션 (처음 한 번)
RoboDK에서 손으로:
1. **Dobot**: `Dobot-Magician.robot` 파일을 연다. 로봇 이름에 `Dobot`이 들어가 있으면 된다 (예: `Dobot Magician`).
2. **SO-101**: `so101` 이름의 프레임만 있으면 된다 (URDF Importer로 가져왔으면 그 프레임 그대로).

그다음 (URDF 옆에 `assets/` STL 폴더가 있어야 함):
```bash
python robodk/build_scene.py --so101-urdf <경로>/so101_new_calib.urdf --layout
```
- SO-101을 URDF의 STL로 다시 조립 (`so101` 아래 `SO101_<링크>` 프레임). 한 번 했으면 다음부터 `--so101-urdf`는 빼도 됨.
- `--layout`: `devices.yaml`의 `robodk.layout` 대로 **모든 위치·자세를 다시 배치** (처음 실행 때는 자동).
  책상 윗면 z=0. SO-101 → 슬롯 → 컨베이어(진행 방향 = 프레임 X) → 끝단 너머 Dobot(끝단을 바라봄) → Dobot 옆 바구니.
  Dobot이 끝단·바구니에 안 닿으면 거리를 바꿔 가며 찾고, 바꾼 값을 알려 준다.
- `DB_home` = `layout.dobot_home_deg` (없으면 라이브러리 홈). 두 로봇을 홈 자세로 놓는다.
- 마지막에 SO-101이 슬롯·컨베이어 시작점에 닿는지 확인해서 출력.
- 옛 위치로 교시한 `DB_conv*`, `DB_basket*` 타깃은 지운다.

배치를 바꾸려면 프레임을 끌지 말고 `robodk.layout` 값을 고친 뒤 `--layout`을 다시 실행한다.
SO-101 손가락이 수직으로 닿는 곳: so101에서 반지름 약 140~240mm, 높이 약 70mm 이하.

**SO-101은 교시할 것이 없다.** RoboDK 로봇이 아니라 링크 프레임을 v2(`so101-mobile-pick`) 기구학으로 직접 움직인다.
Dobot 집기·놓기는 프레임 위치에서 자동 계산(`DB_home`의 도구 방향을 그쪽으로 돌린 자세 + 위로 `dobot_lift_mm`).
RoboDK가 못 풀면 관절 타깃 `DB_conv_above`, `DB_conv`, `DB_basket_above`, `DB_basket`을 만들어 교시하면 그걸 쓴다.

약만 다시 놓기: `python robodk/build_scene.py --reset`. 다 되면 스테이션 저장 (`robodk/medication_cell.rdk`).

## 2. 단독 시연
```bash
python robodk/demo_cycle.py              # A1(MED_A), A2(MED_B) 하나씩
python robodk/demo_cycle.py --loop 3     # 반복 (영상 촬영)
```
배속 `robodk.simulation_speed`, 컨베이어 시간 `robodk.conveyor_run_s`, SO-101 속도 `robodk.soarm_joint_speed`.

## 3. 제어기 연결
```bash
cd controller
python main.py --adapter robodk --once --job sample_job.json
python main.py --adapter robodk --server http://127.0.0.1:8080     # 가짜 서버(tools/fake_server.py)와
```
실패 시연: `devices.yaml robodk.slots`에서 A1을 `MED_B`로 바꾸고 `MED_A` job → `wrong_medication`.

## 설정 (`devices.yaml robodk:`)
| 키 | 뜻 |
|---|---|
| `names` | `soarm_frame`(URDF 프레임), `dobot`(로봇 이름에 들어간 글자), 프레임 이름 |
| `slots` | 슬롯마다 놓을 약 |
| `so101_home_xyz_mm` / `so101_home_deg` | SO-101 홈 (손끝 위치 또는 관절각) |
| `soarm_lift_mm` | 접근 높이 (안 닿으면 자동으로 낮춤) |
| `grasp_radius_mm`, `end_radius_mm` | 집기·도착 판정 거리 |

## SO-101 .robot 파일 만들기
```bash
python robodk/make_so101_robot.py --urdf <경로>/so101_new_calib.urdf
```
- RoboDK 6축 산업용 로봇 형태에 SO-101을 맞춘 로봇 `SO101`을 만들고 `robodk/SO101.robot`으로 저장한다.
- 관절: J1 pan, J2 lift, J3 elbow, **J4 가짜(0° 고정)**, J5 wrist_flex, J6 wrist_roll. 관절값은 URDF/v2와 같은 도 단위.
- DHM 값은 URDF 순기구학에 맞춘 것 (모델 손끝 오차 최대 약 0.2mm). 실행하면 RoboDK에서도 오차를 다시 재서 출력한다.
- 도구 `SO101_TCP` = 손끝 접촉점. 집게는 관절이 아니라 열린 상태로 고정.
- `demo_cycle.py`는 지금처럼 링크 프레임 방식으로 돈다 (.robot은 RoboDK 안에서 직접 쓰거나 공유용).
