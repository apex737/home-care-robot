# Mock Robot

터틀봇 대신 서버와 통신하는 가짜 로봇. 02 문서 3-2 API + **12/15 터틀봇 인계**(HOME 대기 운영) 기준.
Python 3.10+, 표준 라이브러리만 사용.

```bash
cd mock-robot
python3 mock_robot.py                    # HOME 대기(mode=idle, docked=true)로 시작
python3 mock_robot.py --speed 2          # 이동·대기 시간 2배 빠르게
python3 mock_robot.py --server http://<서버IP>:8080
```

| 관제 버튼 / 명령 | 로봇 동작 |
|---|---|
| 활동 미감지 출동 (`check_resident`) | `emergency_started`(activity_alarm, suspected) → 거실·침실 둘러봄 → 결과는 `found` 키보드 명령으로 고름 |
| mmWave 좌표 출동 (`simulate_mmwave`) | 좌표 앞 도착 → `arrived`(영상 시작) → 확인 → 응급 상향 → 사진. 지도 밖 좌표는 `failed(target_out_of_map)` |
| 응급 해제 (`end_emergency`) | `emergency_ended` → HOME 복귀(`docked=true`) |
| 복약 (`medication_reminder`) | HOME 일 때만 접수(아니면 `not_docked`) → `medication.state` delivering → delivered → 15초 → HOME |

| 키보드 명령 | 동작 |
|---|---|
| `found floor` / `found bed` / `found none` | 다음 활동 미감지 출동 1회의 결과(한 번 쓰면 다시 floor): 바닥(영상·응급) / 침대 위(영상 없음, 사진 1장) / 아무도 없음 |
| `nobody` | 다음 복약 배달에서 사람 없음(`person_not_seen`) |
| `cr` / `mm` / `release` | 관제 버튼 대신 서버에 명령 생성 |
| `b` | 순찰 중 카메라 발견(녹화 데모에서는 빠진 내부 시험용 경로) |
| `pause N` / `dup` / `conflict` / `early` | heartbeat 중단 / 중복(200) / 같은 id 다른 내용(409) / 모르는 사고 사진(422) |
| `status` / `q` | 상태 / 종료 |

로봇 쪽 규칙(실제 클라이언트도 같아야 함):
- 명령 결과는 `ack_command_id`를 받을 때까지 매 heartbeat의 `command_result`로 다시 보고. 출동·배달 명령은 **접수 즉시** 결과를 보냄
- 같은 `command_id`는 한 번만 실행, `expires_at` 지나면 `failed(expired)`, 응급 중 출동·배달 명령은 `failed(busy_emergency)`
- 영상(`stream_id`)은 바닥의 사람을 확인한 이벤트의 `detail`에 실음(`person_found` / `arrived` / 재시작 `assessment_updated`)
- 이벤트·사진은 순서대로 보내는 송신함. 사진은 `emergency_started` ACK 뒤에만
- timeout·422·429·5xx는 backoff 재시도, 400·401·403·409는 재시도 없이 기록

개발용 기본값: `robot_id=tb3-01`, 토큰 `dev-tb3-01-token`(infra/db/init/02_seed.sql).
