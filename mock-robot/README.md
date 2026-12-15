# Mock Robot

터틀봇 대신 서버와 통신하는 가짜 로봇. 02 문서 3-2 API 명세(heartbeat · events · captures · heartbeat 응답 명령)를 그대로 따른다.
Python 3.10+, 표준 라이브러리만 사용(설치 없음).

```bash
cd mock-robot
python3 mock_robot.py                    # 정상 순찰 + 키보드 명령
python3 mock_robot.py --auto path-b      # 시작 3초 뒤 경로 B
python3 mock_robot.py --server http://<서버IP>:8080 --interval 2
```

| 키보드 명령 | 동작 |
|---|---|
| `b` | 경로 B: 쓰러진 사람 발견 → `emergency_started`(robot_camera) → `arrived` → `person_found` → 사진 2장 → `capture_done` |
| `mmwave X Y` | 관제 버튼 대신 서버에 `simulate_mmwave` 명령 생성 → heartbeat 응답으로 받아 경로 A 시작 |
| `release` | 관제 버튼 대신 서버에 `end_emergency` 명령 생성 → 결과 보고 → `emergency_ended` |
| (자동) | 약이 준비되면 서버가 보내는 `medication_reminder` 를 받아 복약 알림 로그 (응급 중이면 `failed(busy_emergency)`) |
| `pause N` | heartbeat N초 중단 (10초 연결 확인 중 / 30초 응답 없음) |
| `dup` / `conflict` / `early` | 중복 재전송(200) / 같은 id 다른 내용(409) / 모르는 event_id 사진(422) |
| `status` / `q` | 상태 / 종료 |

로봇 쪽 규칙(팀원 클라이언트도 같아야 함):
- 명령 결과는 서버가 `ack_command_id`를 줄 때까지 매 heartbeat의 `command_result`로 다시 보고
- 같은 `command_id`는 한 번만 실행, `expires_at` 지나면 `failed(expired)`, 응급 중 `simulate_mmwave`는 `failed(busy_emergency)`
- 이벤트·사진은 순서대로 보내는 송신함 사용. 사진은 `emergency_started` ACK 뒤에만 나감
- timeout·422·429·5xx는 backoff 재시도, 400·401·403·409는 재시도 없이 기록. 사진 422는 약 30초 뒤 로컬 보관

개발용 기본값: `robot_id=tb3-01`, 토큰 `dev-tb3-01-token`(infra/db/init/02_seed.sql).
