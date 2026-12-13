# 로봇 → 서버 인터페이스 합의 메모 (12/13, 터틀봇 담당 → 서버·약품 담당)

기준 문서는 `ref/02-기술스택_SW구조도_인터페이스_정의표.pdf` 이고, **필드 이름·구조·엔드포인트는 바꾸지 않았다.**
아래는 명세가 값을 정해 두지 않아 로봇이 임의로 채우고 있는 것, 그리고 관제 쪽 동작에 영향을 주는 결정이다.
12/19 연동 점검 전에 확인 부탁. 다르게 원하면 로봇 쪽을 맞춘다.

## A. 지금 로봇이 보내는 값 (명세에 목록이 없던 것)

| # | 어디 | 값 | 언제 |
|---|---|---|---|
| A1 | `capture_done.detail` | `{"total": 정수, "reason": 문자열 또는 null}` | 촬영이 끝날 때. 다른 키는 없음 |
| A2 | `capture_done.detail.reason` | `null`(정상) / `face_not_visible`(얼굴 안 보임, 얼굴 없는 사진이라도 올림) / `person_not_visible`(사진 0장) / `some_angles_unsafe`(추가 각도 자리가 막힘) / `time_limit`(60초 상한) / `emergency_ended`(촬영 중 응급 종료) / `person_not_found`(사람을 못 찾고 끝남, total 0) | |
| A3 | `command_result.error` | `busy_emergency`(명세) / `invalid_parameters`(simulate_mmwave 의 x·y 이상) / `target_out_of_map`(좌표가 방 밖) / `nav2_unavailable`(주행 모듈 없음) / `not_in_emergency`(응급 아닌데 end_emergency) / `event_mismatch`(end_emergency 의 event_id 가 진행 중 사고와 다름) | status=failed 일 때 |
| A4 | `evidence.surface` | `floor` / `furniture` / `unknown` | 사람 박스 아래점을 바닥에 투영해서 판단 |
| A5 | `evidence.activity` | `stationary` / `moving` / `unknown` | 경로 B 를 suspected 로 신고할 때는 `unknown` 일 수 있음 |
| A6 | 경로 B(`robot_camera`) 의 `severity` | `emergency`(바닥 누움 + 10초 정지 확인) 또는 **`suspected`**(누움은 봤지만 정지 확인을 못 함) | 명세 예시는 emergency 만 있었음 |
| A7 | 경로 B 의 `target` | 사람 추정 좌표 `{x, y}` (명세: null 허용) | 바닥 투영, 시뮬 오차 0.06~0.10m |
| A8 | heartbeat `mode=error` + `modules.navigation=error` | 로봇이 끼어 복구 3회 실패, 또는 순찰 연속 실패 3회 | 60초마다 스스로 재시도 |
| A9 | `emergency_ended.severity` | 그 사고의 마지막 severity | |
| A10 | `arrived` / `nav_failed` / `person_found` / `person_not_found` 의 `detail` | `null` | |
| A11 | `emergency_started.detail` | `{"stream_id": "<event_id>"}`. 영상 송출 도구가 없으면 `null` | 시청 주소는 서버가 만든다: `http://<로봇 노트북 IP>:8889/<stream_id>` (MediaMTX WebRTC) |

## B. 관제 쪽 동작에 영향을 주는 결정 (12/13)

1. **알림 등급**: 로봇은 애매해도 다 보낸다(신고 누락 방지). 알람 피로는 관제가 등급으로 줄인다.
   - `severity=emergency` → 경고음 + 팝업
   - `severity=suspected` → 소리 없이 목록 강조
   - 같은 사고에서 `assessment_updated` 로 severity 가 바뀌면 그 등급으로 전환
2. **경로 A 격상**: 로봇이 가서 바닥 누움 + 10초 정지를 확인하면 `assessment_updated` 로 `suspected → emergency`.
3. **로봇이 스스로 끝내는 사고**(도전 기능, 아래 C): 로봇이 `emergency_ended` 를 `detail: {"reason": "self_recovered"}` 로 보낸다.
   서버는 사고를 자동 해결하지 않고 **"확인 필요"** 로 표시한다(경고음 없음). 명세의 "로봇 모드 종료로 사고를 자동 해결하지 않는다" 유지.

## C. 도전 기능에서 새로 생길 값 (12/17~18 구현 예정, 아직 안 보냄)

"괜찮으세요?" 확인 흐름: 바닥 누움 + 10초 정지 → 즉시 suspected 신고 → 로봇 스피커로 질문 →
무응답 10초 또는 "도와줘" → emergency / "괜찮다" → 옆에서 누움→앉음 변화 확인(60초) → 확인되면 스스로 종료, 못 앉으면 emergency.
질문할 수 없는 상태(스피커·응답 입력 없음)면 묻지 않고 바로 emergency.

| # | 어디 | 값 |
|---|---|---|
| C1 | `evidence.voice_response` | `unknown`(묻지 않음·물을 수 없음, 지금 값) / `responded_ok` / `help_requested` / `no_response` |
| C2 | heartbeat `modules.speaker` | `ok` / `error` / `unknown` (지금은 항상 unknown) |
| C3 | 새 명령 `person_response` (나중) | `parameters: {"answer": "ok" \| "help"}`. 관제 화면 버튼으로 사람 응답을 대신 넣는 데모용. 로봇은 먼저 노트북 키보드 입력으로 만들고, 서버 쪽이 준비되면 받는다 |
| C4 | `emergency_ended.detail.reason` | `self_recovered` (B3) |

## D. 영상 송출 방식 (참고)

카메라 → 로봇 노트북 ffmpeg(H.264) → **RTSP** → MediaMTX(로봇 노트북) → **WebRTC** → 관제 브라우저.
명세의 "WHIP 등" 중 올리는 구간만 RTSP(노트북 안). 관제가 보는 쪽은 WebRTC 그대로라 서버는 stream_id 로 주소만 만들면 된다.
