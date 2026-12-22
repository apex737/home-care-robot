# soarm_wrist — 손목 카메라로 블록 찾아 집기 (so101-mobile-pick v2에서 가져옴)

약품 제어기의 SO-ARM은 **블록은 손목 카메라로 찾아 집고**, 컨베이어에는 **저장한 고정 자세**로 놓는다.
이 폴더는 v2의 `robot/`, `vision/`(→ `wristvision/`), `steps/`를 거의 그대로 옮긴 것.

바뀐 점
- 팔 포트: 새 SO-ARM (`robot/devices.py`, `…5B14030764`)
- 팔 보정: `controller/config/soarm/med_follower_arm.json`, `gripper.json` (`controller/tools/soarm_calibrate.py`가 만든 것)
- 책상 위라 터틀봇 몸체 없음 (`mount.bumper_x_m` 기본 0)
- `vision` → `wristvision` (제어기의 D435i `vision` 패키지와 이름이 겹쳐서)
- 단계 스크립트는 어디서 실행해도 이 폴더 기준 경로(`calibration/`, `steps/logs/`)를 씀

보정 파일은 `calibration/`에 새로 만든다 (v2 파일은 다른 팔·터틀봇 위라 못 씀).

## 보정 순서 (한 번)

`~/Projects/medication`에서:

| 단계 | 명령 | 하는 일 |
|---|---|---|
| 0 | `python soarm_wrist/steps/cam_check.py` | 손목 카메라 화면 확인 |
| 1 | `python soarm_wrist/steps/m5_teach_park.py` | 접힌 자세(park) 저장 — 토크 OFF로 읽기만 |
| 2 | `python soarm_wrist/steps/m1_floor_check.py` | 손끝으로 **책상(블록 놓는 면)** 4~6곳을 짚어 높이·기울기 → `mount.json`. 몸체 거리를 물으면 **0** |
| 3 | `python soarm_wrist/steps/m2_teach_look_pose.py` | 블록 놓는 곳을 내려다보는 '보는 자세' (그리퍼 수직, 출력 '아래 방향' 1에 가깝게) |
| 4 | `python soarm_wrist/steps/m3_collect_camera.py --color yellow` → `python soarm_wrist/steps/m3_solve_camera.py <로그> --save` | 손목 카메라 픽셀 → 책상 좌표 보정 (화면 9칸에 고르게 12~15점) |
| 5 | `python soarm_wrist/steps/m4_pick_test.py --color red` | 찾기 → 집기 → 같은 자리 놓기 → 다시 찍어 오차 확인 |

그다음 제어기(`controller/`)에서:
```bash
python tools/test_soarm.py --goto conveyor_drop.above      # 컨베이어 자세 확인 (look, park도 됨)
python tools/test_soarm.py --med MED_A                     # 빨간 블록 찾아 집기 → 컨베이어에 놓기
python tools/test_soarm.py --med MED_B -n 5                # 노란 블록 5번 (성공률·시간)
```
`devices.yaml`: `soarm.mode: wrist`, `soarm.colors: {MED_A: red, MED_B: yellow}`.
컨베이어 자세는 `config/soarm_poses.yaml`의 `conveyor_drop.above/release` (`tools/measure_pose.py soarm`).
