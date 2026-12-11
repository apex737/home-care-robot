# Step 5. 응급 시작 두 경로 (A 좌표 이동, B 순찰 중 발견)

## 목표
두 감지 경로가 모두 같은 `emergency_started` 이벤트로 응급 모드를 시작하게 한다.
- 경로 A: 관제 화면 데모 버튼(mmWave 대체) → heartbeat 응답 `simulate_mmwave {x, y}` → 순찰 중단 → 좌표로 이동
- 경로 B: 순찰 중 "누워도 되는 구역" 밖에서 누운 사람 발견 → 정지 → 10초 관찰 → 움직임 없으면 응급

## 완료 기준
- [ ] 경로 A: `simulate_mmwave` 수신 후 `emergency_started` 전송까지 2초 이내, 좌표 쪽으로 출발
- [ ] 경로 B: 구역 밖 누움 + 10초 정지 시 `emergency_started` (source=robot_camera)
- [ ] 경로 B: 침대·소파 구역 안의 누움, 10초 안에 움직인 경우는 응급 아님
- [ ] 두 경로 모두 `mode` 가 emergency 로 바뀌고 heartbeat에 `event_id` 가 실림
- [ ] 응급 중 다른 명령은 `command_result` failed(`busy_emergency`)

## 환경
- 시뮬레이션 + Mock 서버, 경로 B는 Gazebo 카메라 또는 웹캠 입력

## 할 일
- [ ] 상태기계: patrol → (A/B 트리거) → emergency
- [ ] heartbeat 응답에서 `command_id`, `command`, `expires_at`, `parameters` 파싱, 같은 `command_id` 중복 실행 금지, 만료 명령 무시
- [ ] 경로 A: `simulate_mmwave` → 순찰 `go_to` 취소 → `event_id` 발급 → `emergency_started` (source=simulation, severity=suspected, target={x, y}, evidence=null) → 좌표로 이동
- [ ] 설정 파일에 "누워도 되는 구역"(침대·소파) 다각형 정의
- [ ] 경로 B: posture=lying 확정 + 사람 위치가 구역 밖 → 로봇 정지 → 10초 관찰 → 키포인트 거의 불변이면 `emergency_started` (source=robot_camera, severity=emergency, target=null 허용, evidence 필수)
- [ ] `event_id` 형식 `evt-YYYYMMDD-NNNN`, `message_id` = `{event_id}-01` 부터
- [ ] Mock 서버에 데모 버튼 대용 엔드포인트(다음 heartbeat 응답에 simulate_mmwave 싣기)
- [ ] 이벤트 전송은 사진·영상 준비를 기다리지 않고 즉시

## 참고: events 필드
`event_id`, `message_id`, `robot_id`, `ts`, `type`, `source`(robot_camera / mmwave / watch / manual / simulation), `severity`(suspected / emergency / unknown), `abnormal_type`(fall_suspected / abnormal_posture / unresponsive / help_requested / unknown), `mode`, `map_id`, `pose`, `room`, `target`, `evidence {posture, surface, activity, voice_response}`, `detail`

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

