# Step 3. 순찰 노드 + heartbeat 1~2초 HTTP 전송

## 목표
방들을 정해진 순서로 계속 도는 순찰 노드와, 로봇 상태를 1~2초마다 서버로 보내는 리포터를 만든다.

## 완료 기준
- [ ] 순찰이 living → bedroom → kitchen → bathroom → … 로 끊김 없이 반복 (30분 이상)
- [ ] `POST /api/robot/heartbeat` 가 1~2초 주기로 전송되고, Mock 서버 로그에 `seq` 가 빠짐없이 증가
- [ ] heartbeat 응답 `{"command":"none"}` 을 받아 파싱 (명령 실행은 Step 5·7)
- [ ] 서버가 꺼져 있어도 순찰은 멈추지 않음

## 환경
- 시뮬레이션 + 노트북 Mock 서버(간단한 Flask/FastAPI). 실제 Spring 서버가 준비되면 `SERVER_URL` 만 바꿈

## 할 일
- [ ] 순찰 노드: 방 순서 리스트를 설정으로, Step 2 `go_to` 반복 호출, 도착 후 대기 시간 파라미터
- [ ] 모드 상태 변수 `mode` (patrol / emergency / charging / idle / error)
- [ ] 리포터 노드: pose, nav_state, room, battery 구독 → JSON 생성 → HTTP POST
- [ ] `boot_id` (프로세스 시작마다 새로), `seq` (1부터 증가), `ts` (offset 포함)
- [ ] `person` 필드는 Step 4 전까지 `detected: null`, `observation_quality: "unavailable"`
- [ ] `modules` (camera / navigation / pose_detection / microphone / speaker: ok / error / unknown)
- [ ] 설정 파일: `SERVER_URL`, 토큰, `robot_id`, 주기
- [ ] heartbeat는 실패해도 재전송하지 않음 (다음 주기에 새 값 전송)
- [ ] Mock 서버 만들기: heartbeat 받고 로그, 응답으로 `{"command":"none"}`

## 참고: heartbeat 필드
`robot_id`, `boot_id`, `seq`, `ts`, `mode`, `event_id`(응급 중만), `map_id`, `pose`, `room`, `nav_state`, `battery`(0~1), `person {detected, confidence, room, posture, activity, observation_quality, observed_at}`, `modules`, `command_result`

## 진행 기록

| 날짜 | 한 일 | 막힌 점 / 메모 |
|---|---|---|
|  |  |  |

## 결과 보고

- 완료일:
- 완료 기준 충족 여부:
- 결과물 (코드 경로, 영상·스크린샷, 로그):
- 측정값:
- 남은 문제 / 다음 스텝에 넘길 것:

