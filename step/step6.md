# Step 6. 사람 곁 정차 + WebRTC 스트리밍 + 사진 전송

## 목표
응급 모드에서 사람 곁 접근점에 정차하고, 실시간 영상을 MediaMTX로 송출하며, 얼굴이 보이는 첫 유효 사진을 즉시 서버로 올린다. 추가 각도는 안전할 때만 찍고 `capture_done` 으로 마친다.

## 완료 기준
- [ ] 대상 좌표에서 0.7m 떨어진 빈 접근점에 정차 → `arrived` (실패 시 `nav_failed`)
- [ ] 사람 확인 → `person_found` / `person_not_found` (판단 변경 시 `assessment_updated`)
- [ ] 응급 시작~종료 동안 WebRTC 영상 송출, 관제 화면 지연 1초 안팎
- [ ] 첫 유효 사진(얼굴 키포인트 보임)이 `person_found` 직후 업로드됨
- [ ] 추가 사진 최대 3장, 촬영 전체 60초 상한, `capture_done` 에 실제 장수·실패 사유

## 환경
- 시뮬레이션으로 접근 로직 개발 → 12/21~23 실물 Pi 카메라로 영상·사진 확인
- MediaMTX는 노트북에서 실행 (WHIP 송출)

## 할 일
- [ ] 접근점 계산: 대상 좌표 둘레 0.7m 원에서 costmap상 빈 점 선택
- [ ] 경로 A에서 사람이 안 보이면: 제자리 360° 탐색 → 좌표 반경 1m 접근점 2곳 → 그래도 없으면 `person_not_found`
- [ ] `person_found` 에 evidence 채우기 (경로 A는 여기서 처음 채움)
- [ ] MediaMTX 설치·실행, 카메라 스트림을 WHIP으로 송출 (`stream_id` 는 `emergency_started` 의 detail에)
- [ ] 유효 사진 판정: 사람 detected + 얼굴 키포인트(코·눈·귀) 보임, 640×480 JPEG 품질 80
- [ ] `POST /api/robot/captures` multipart (meta JSON 문자열 + image). `emergency_started` ACK 이후에만 업로드
- [ ] 추가 각도: costmap상 안전한 점만, 목표 90° 간격, 좁으면 전신 포기하고 근접 촬영
- [ ] `capture_done` 이벤트 전송
- [ ] 얼굴이 안 보이는 자세(엎드림 등)에서의 처리 결정 후 기록
- [ ] (12/21 HW) Pi 카메라(OV5647, 고정 초점) 0.7m 초점 확인: 마네킹 0.7m에서 선명도(Laplacian 분산) 측정, 흐리면 렌즈를 돌려 0.7m에 맞춤. 조명이 어두우면 노이즈가 커지니 데모 조명도 함께 점검

## 참고: captures meta
`event_id`, `capture_id`(UUID), `robot_id`, `ts`, `seq`, `total`(촬영 중 null), `pose`, `room`, `detection {detected, confidence, bbox [x1,y1,x2,y2]}`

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

