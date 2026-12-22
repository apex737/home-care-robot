# 약품 작업 제어기

> **12/22 변경:** 실제 제어기는 「약품 제어기 ↔ 서버 연동 명세」(12/22)를 따르는 팀 제어기 코드를 쓴다.
> 서버도 그 명세에 맞췄으므로, 이 폴더의 `med_controller.py`·`drivers/`(옛 프로토콜, Dobot → 컨베이어 → SO-ARM 순서)는 **서버와 맞지 않는다**.
> 하드웨어 없이 서버·관제 화면을 시험할 때는 `sim_controller.py`를 쓴다.
>
> ```bash
> python3 sim_controller.py --server http://localhost:8080 --speed 5
> # 키보드: fail conveyor_timeout | fail wrong_medication | fail robot_not_ready ... / reset / status / q
> ```


서버에서 준비 작업을 받아 **Dobot 집기 → 컨베이어 이송 → D435i 도착 확인 → SO-ARM 적재**를 실행하고 단계마다 보고한다.
완료(prepared)되면 서버가 터틀봇에 `medication_reminder` 명령을 만들어 복약 알림.

```bash
cd medication/controller
python3 med_controller.py               # config.json 대로 (기본: 전부 mock)
python3 med_controller.py --speed 2     # mock 동작 2배 빠르게
```

| 키보드 명령 | 동작 |
|---|---|
| `fail placing` | 다음에 실행되는 해당 단계에서 실패(진행 중인 작업 포함) (picking / conveying / arrived / placing) |
| `estop` | 비상정지 토글. estop 중에는 서버가 작업을 주지 않음 |
| `status` / `q` | 상태 / 종료 |

## 구조

```
med_controller.py     서버 통신(heartbeat·작업 수신·진행 보고) + 작업 순서
config.json           장비별 mock/real 선택, 좌표·시간·포트 (null 이면 real 로 시작 거절)
drivers/
  station.py          한 사이클 = 장비 4개를 순서대로. 실패 시 컨베이어부터 정지
  dobot.py            Mock / Magician(pydobot): 슬롯 → 컨베이어 시작점
  conveyor.py         Mock / TCP(RP5 conveyor_server.py): run_seconds 만큼 이송
  camera.py           Mock / D435i(pyrealsense2) HSV: 끝 지점 ROI 의 색으로 도착·종류 판별
  so_arm.py           Mock / so101-mobile-pick 의 arm_cli.py 호출: pick --color → place
tools/                21일 HW 시간에 쓰는 측정 스크립트 (코드 작성 없이 값만 채움)
  dobot_teach.py      손으로 옮기고 Enter → 좌표를 config 에 저장
  conveyor_test.py    단독 시험, 이송 시간 재서 저장
  hsv_tune.py         사진으로 ROI 잡기, 색 판별 확인
```

장비마다 mock/real 을 따로 고르므로 **하나씩 실물로 바꿔 가며** 전체 흐름을 돌릴 수 있다.
모형 약 ↔ 색은 `config.json` 의 `medications` (MED_A=red, MED_B=blue). 색 범위는 SO-ARM 코드와 같다.

## 21일 HW 순서 (값 채우기만, 코드 수정 없음)

실물 장비용 패키지(제어기 PC): `pip install pydobot pyrealsense2 opencv-python-headless numpy`

| 순서 | 장비 | 할 일 | 채워지는 값 |
|---|---|---|---|
| 1 | 컨베이어 | RP5 에서 `conveyor_server.py` 실행(아래 RP5 문서) → `tools/conveyor_test.py --host <RP5> status` → `run 2` | `conveyor.host` |
| 2 | D435i | `hsv_tune.py snap` → 사진에서 끝 지점 좌표 → `hsv_tune.py roi x1 y1 x2 y2 --save` → 약 놓고 `check` | `camera.roi` |
| 3 | 컨베이어 | `conveyor_test.py --host <RP5> measure --save` (약이 ROI 에 닿을 때 Enter) | `conveyor.run_seconds` |
| 4 | Dobot | `dobot_teach.py --port /dev/ttyUSB0 home` → `conveyor_drop` → `slot A1` → `slot B1` | `dobot.*` |
| 5 | SO-ARM | 컨베이어 끝에 고정 → so101-mobile-pick 에서 m1(작업면) → m2(보는 자세: 끝 지점 위) → m3(손목 카메라 보정) → m5(접힌 자세) → m6 place(분류함 위) | so101 쪽 `calibration/` |
| 6 | 전체 | `config.json` 의 `drivers` 를 하나씩 `real` 로 → 관제에서 "지금 실행" | |

## 알아 둘 것

- **SO-ARM 분류함이 2개 이상이면**: 지금 `arm_cli.py` 의 내려놓는 자세가 하나뿐이다. 분류함별 자세가 필요하면
  so101-mobile-pick 의 `POSE_FILES` 와 `place` 에 자세 이름 옵션을 추가해야 한다(그 저장소 수정). 데모를 분류함 하나로 하면 수정 없음.
- **Dobot 집기 도구**: 기본 흡착(`end_effector: suction`). 그리퍼면 `gripper`.
- **실패 시**: 컨베이어를 먼저 멈추고 실패를 보고한다. 자동 재실행하지 않는다. 실제 위치를 사람이 확인한 뒤 관제에서 다시 실행.
- **SO-ARM 은 별도 venv**(`~/arm-venv`)의 파이썬으로 실행된다. 제어기와 같은 PC 에 팔이 연결되어 있어야 한다.
