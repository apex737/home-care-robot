# 로봇 ↔ API 서버 통신 인터페이스 명세서 (최신 구현 기준)

> **기준일**: 2026-12-23 (12/23 추가: mmWave 센서 TCP 소켓 8절, VLM 확인 사진 meta)  
> **대상**: 백엔드 API 서버 / 관제 프론트엔드 담당자 (현재 Mock 서버로 검증 완료된 로봇 측 실제 구현 기준)  
> **기준 코드**: `ros2_ws/src/tb3_core/tb3_core/` (`robot_node.py`, `http_sender.py`, `heartbeat.py`, `events.py`, `captures.py`, `emergency.py`, `medication.py`, `outbox.py`, `streamer.py`, `mmwave_link.py`), `mock_server/mock_server.py`, `tools/real/demo_real.yaml`, `tools/real/up.sh`

---

## 1. 전체 구조 및 엔드포인트 요약

로봇(`tb3_robot`)은 서버로 **3개의 HTTP POST API**만 호출합니다. (Mock 서버의 `/mock/*` 경로는 시험 스크립트 전용이며 로봇은 호출하지 않습니다.)  
이와 별도로 로봇 노트북은 **mmWave 센서가 낙상 좌표를 바로 보내는 TCP 소켓(포트 9100)** 을 엽니다(8절). API 서버는 이 소켓에 관여하지 않고, 결과는 기존 `events`(`source="mmwave"`)로 받습니다.  
실시간 영상은 API 서버를 거치지 않고 로봇 노트북의 **MediaMTX(WebRTC)** 로 중계하며, 관제 화면은 이벤트의 `detail.stream_id`를 받아 직접 재생합니다.

| 구분 | 방향 | 엔드포인트 / 주소 | Content-Type | 주기 / 특성 | 타임아웃 |
|------|------|-------------------|--------------|-------------|----------|
| 상태 보고 & 명령 수신 | 로봇 → 서버 (응답으로 명령 수신) | `POST /api/robot/heartbeat` | `application/json` | 1.0초 주기, 재전송 없음(최신 1건 유지) | 1.0초 |
| 응급 이벤트 전송 | 로봇 → 서버 | `POST /api/robot/events` | `application/json` | 상태 변화 시, SQLite FIFO 순서 보장·재전송 | 2.0초 |
| 현장 사진 업로드 | 로봇 → 서버 | `POST /api/robot/captures` | `multipart/form-data` | 사람 확인 시, `emergency_started` ACK 후 전송 | 5.0초 |
| 실시간 영상 중계 | 로봇 노트북 → 관제(Vue) | `http://<로봇노트북IP>:8889/<stream_id>` | WebRTC (H.264) | 응급 중 조건 충족 시 시작, 종료 시 중단 | — |
| 낙상 좌표 수신 (경로 A) | mmWave 센서 → 로봇 노트북 | `tcp://<로봇노트북IP>:9100` | 줄 단위 JSON (UTF-8, `\n`) | 감지 즉시, 메시지마다 `ack` 응답 | 응답 3.0초 |

### 공통 규약

- **인증 헤더** (3개 API 공통):
  ```http
  Authorization: Bearer <token>
  ```
  - 로봇은 환경변수 `TB3_SERVER_TOKEN`이 있으면 우선 사용하고, 없으면 `robot.yaml`의 `token` 사용 (서버 시드 기준: `dev-tb3-01-token`).
- **시각 형식**: ISO 8601 + 타임존 오프셋, 밀리초 표기 (기본 `Asia/Seoul`, 예: `2026-12-22T14:40:00.123+09:00`). 서버 응답 `expires_at`의 `Z`(UTC) 표기도 정상 파싱.
- **좌표계**: ROS `map` 좌표계 (`x`, `y`: m / `yaw`: rad, 소수점 3자리 반올림).
- **시계 동기화 필수**: 로봇이 로컬 시계로 명령의 `expires_at`을 검사합니다. 서버와 1분 이상 어긋나면 모든 명령이 `failed(expired)` 처리됩니다.

---

## 2. `POST /api/robot/heartbeat`

로봇의 실시간 상태(위치·모드·배터리·사람 감지·도킹·복약 진행·명령 처리 결과)를 1초마다 전송하고, **HTTP 200 응답 본문**으로 서버 명령과 직전 명령 결과의 ACK를 받습니다.

### 2-1. 전송·순서 규칙

- **주기**: 1.0초 (`heartbeat_period`). 이전 요청이 끝나기 전에 다음 주기가 오면 대기 중이던 이전 heartbeat를 버리고 최신 1건만 보냅니다(재전송 안 함).
- **`boot_id` / `seq`**: 프로세스 기동마다 새 8자리 hex `boot_id`를 생성하고 `seq`는 1부터 단조 증가합니다(전송 실패해도 증가). 서버는 같은 `boot_id`에서 이미 받은 `seq` 이하의 지연 패킷을 최신 상태 갱신에서 무시해야 합니다.
- **서버 연결 끊김 판정(참고)**: 마지막 수신 후 10초 `연결 확인 중`, 30초 `응답 없음`.

### 2-2. Request Body (`application/json`)

```json
{
  "robot_id": "tb3-01",
  "boot_id": "a1b2c3d4",
  "seq": 42,
  "ts": "2026-12-22T14:40:00.120+09:00",
  "mode": "idle",
  "event_id": null,
  "map_id": "home-01",
  "pose": { "x": 0.185, "y": -0.170, "yaw": 0.012 },
  "room": "living",
  "nav_state": "idle",
  "battery": 0.875,
  "person": {
    "detected": null,
    "confidence": null,
    "room": null,
    "posture": "unknown",
    "activity": "unknown",
    "observation_quality": "unavailable",
    "observed_at": null
  },
  "modules": {
    "camera": "ok",
    "navigation": "ok",
    "pose_detection": "ok",
    "microphone": "unknown",
    "speaker": "unknown"
  },
  "command_result": null,
  "docked": true,
  "medication": null
}
```

#### Request 필드 명세

| 필드 | 타입 | 필수 | 허용값 / 설명 |
|------|------|------|---------------|
| `robot_id` | string | Y | 로봇 ID (기본 `"tb3-01"`) |
| `boot_id` | string | Y | 프로세스 실행별 고유 ID (8자리 hex) |
| `seq` | integer | Y | 해당 `boot_id` 내 1부터 증가 |
| `ts` | string | Y | ISO 8601 + offset (ms) |
| `mode` | string | Y | `"patrol"` \| `"emergency"` \| `"charging"` \| `"idle"` \| `"error"`<br>*(현재 실물 데모 운영은 평소 HOME 대기이므로 평소 `"idle"`, 복약 중에도 `"idle"` 유지)* |
| `event_id` | string \| null | Y | `mode == "emergency"`일 때만 `"evt-YYYYMMDD-NNNN"`, 그 외 `null` |
| `map_id` | string | Y | 맵 ID (기본 `"home-01"`) |
| `pose` | object \| null | Y | `{"x": float, "y": float, "yaw": float}` (위치 추정 불가 시 `null`) |
| `room` | string \| null | Y | 현재 로봇이 속한 방 이름 (`"living"`, `"bedroom"` 등). `pose == null`이면 반드시 `null` |
| `nav_state` | string | Y | `"idle"` \| `"moving"` \| `"arrived"` \| `"failed"` |
| `battery` | float \| null | Y | `0.0` ~ `1.0` (OpenCR `/battery_state`, 미수신 시 `null`) |
| `person` | object | Y | 아래 `person` 상세 참조 |
| `modules` | object | Y | 키: `camera`, `navigation`, `pose_detection`, `microphone`, `speaker`<br>값: `"ok"` \| `"error"` \| `"unknown"` (`microphone`, `speaker`는 현재 `"unknown"`) |
| `command_result` | object \| null | Y | `{"command_id": string, "status": "completed"\|"failed", "error": string\|null}`<br>서버 응답에서 일치하는 `ack_command_id`를 받을 때까지 매 heartbeat에 반복 전송 |
| `docked` | boolean | Y | HOME 벽 앞 정차 완료 여부 (`true`/`false`). 약품 적재 가능 조건 |
| `medication` | object \| null | Y | `{"command_id": string, "state": string}` 또는 `null`. 배달 시작 후 마지막 값을 다음 배달 전까지 매 heartbeat에 유지하므로 **`(command_id, state)`가 바뀔 때만** 상태 전이 처리 |

#### `person` 객체 필드

| 필드 | 타입 | 허용값 / 설명 |
|------|------|---------------|
| `detected` | boolean \| null | `true`(확정 검출), `false`(유효 관찰·미발견), `null`(관찰 불가) |
| `confidence` | float \| null | `0.0` ~ `1.0`, 미검출·불가 시 `null` |
| `room` | string \| null | 사람 바닥 투영 위치의 방(투영 불가 시 로봇 방), 미검출 시 `null` |
| `posture` | string | `"lying"` \| `"sitting"` \| `"standing"` \| `"unknown"` |
| `activity` | string | `"stationary"` \| `"moving"` \| `"unknown"` |
| `observation_quality` | string | `"valid"` \| `"occluded"` \| `"unavailable"` |
| `observed_at` | string \| null | ISO 8601 또는 `null` |

> **중요 규칙 (관제 화면 연동 시 참고)**:
> 1. `docked == true`일 때 카메라는 벽을 보므로 `person`을 관찰 불가(`detected: null, observation_quality: "unavailable"`)로 보냅니다. 활동 그래프 집계에서 제외해 주세요.
> 2. `mode == "emergency"` 중 해당 사고의 `person_found` 이벤트를 보내기 전에는 `detected: true`여도 `detected: false, posture: "unknown", activity: "unknown"`으로 낮춰 보냅니다(관제 카드와 사고 상세 화면 불일치 방지).

#### `medication.state` 값

| 값 | 의미 |
|----|------|
| `"delivering"` | 명령 접수 ~ 할머니 자리에서 사람 확인·음성 안내 전 |
| `"delivered"` | 사람 확인 후 근접 정차·음성 안내 재생 완료 (15초 대기·후진·HOME 복귀 중·복귀 후에도 유지) |
| `"person_not_seen"` | 도착 후 360° 탐색해도 사람 미발견 → 복귀 (**응급 아님**) |
| `"aborted"` | 전달 전 응급 발생 또는 주행 실패로 중단 |

### 2-3. Response Body (`application/json`, HTTP `200`)

명령이 없을 때:
```json
{
  "command": "none",
  "ack_command_id": "cmd-012"
}
```

명령을 내릴 때:
```json
{
  "command_id": "cmd-013",
  "command": "check_resident",
  "event_id": null,
  "expires_at": "2026-12-22T05:41:00.000Z",
  "parameters": null,
  "ack_command_id": null
}
```

#### Response 필드 명세

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `command` | string | Y | `"none"` 또는 아래 지원 명령명 중 하나 |
| `ack_command_id` | string \| null | 권장 | 로봇이 방금 보낸 `command_result.command_id` 확인 응답. 일치하면 로봇이 `command_result` 재전송을 중단 (모르는 ID가 와도 에코 ACK 권장) |
| `command_id` | string | 명령 시 필수 | 명령 고유 ID. 없으면 무시. 로봇은 최근 200개를 기억해 동일 ID 중복 실행 방지 (결과 받을 때까지 서버가 계속 실어 보내도 1회만 실행) |
| `event_id` | string \| null | 선택 | `end_emergency` 시 종료할 사고 ID (지정 시 진행 중 `event_id`와 일치 검사) |
| `expires_at` | string \| null | 권장 | 명령 만료 시각(ISO 8601). 경과 시 실행하지 않고 `failed(expired)` 보고 |
| `parameters` | object \| null | 명령별 | 명령 추가 파라미터 |

### 2-4. 서버 → 로봇 지원 명령 목록

| `command` | `parameters` / 필드 | 로봇 동작 | `command_result` 응답 시점 |
|-----------|---------------------|-----------|----------------------------|
| `check_resident` | 없음 (`null` 또는 `{}`) | 대기/복약 중단 → `emergency_started(source="activity_alarm", abnormal_type="unresponsive", severity="suspected", target=null)` → 지정된 방(`check_rooms`) 탐색 | 접수 즉시 `completed` |
| `simulate_mmwave` | `parameters: {"x": float, "y": float}` | 대기/복약 중단 → `emergency_started(source="simulation", abnormal_type="fall_suspected", severity="suspected", target={x,y})` → 좌표 0.7m 앞 접근·탐색 | 접수 즉시 `completed` |
| `medication_reminder`<br>`deliver_medication` | `parameters` 선택 (`job_id`, `medication_name` 등은 로그만 기록; 로봇은 설정된 `med_spot`으로 이동) | `docked == true`일 때만 접수 → 독 후진 이탈 → 사람 앞 5cm 근접 정차 → 음성 안내(`delivered`) → 15초 대기 → 후진 → HOME 복귀 (`mode`는 `"idle"` 유지) | 접수 즉시 `completed`<br>(진행은 `heartbeat.medication`으로 보고) |
| `end_emergency` | `event_id` (선택) | 촬영 중단·영상 송출 종료 → `emergency_ended` 발행 → HOME 복귀(`idle`) 또는 순찰(`patrol`) 재개 | 처리 후 `completed` |

> `medication_reminder`와 `deliver_medication`은 완전히 동일한 핸들러로 처리됩니다. 서버는 `medication_reminder`를 그대로 사용하면 됩니다.

### 2-5. `command_result.error` 전체 코드표 (`status == "failed"`)

로봇은 `error` 문자열을 **최대 100자**로 절단해 보냅니다.

| `error` 코드 | 발생 원인 |
|--------------|-----------|
| `expired` | 수신 시점에 `expires_at`이 이미 지남 |
| `busy_emergency` | 응급 모드(`mode == "emergency"`) 중에 `end_emergency` 외 다른 명령 수신 |
| `unsupported_command` | 지원하지 않는 `command` 이름 |
| `invalid_parameters` | `simulate_mmwave`에 숫자형 `parameters.x`, `y`가 없음 |
| `target_out_of_map` | `simulate_mmwave` 좌표가 맵의 어떤 방(`rooms`)에도 속하지 않음 |
| `nav2_unavailable` | NAV2 액션 서버 미준비 |
| `no_rooms_to_check` | `check_resident` 시 탐색할 방(`check_rooms`) 목표가 없음 |
| `not_docked` | 복약 명령 시 로봇이 HOME에 정차(`docked == true`)해 있지 않음 |
| `no_med_spot` | rooms 파일에 `med_spot` 미설정 |
| `not_in_emergency` | 응급 중이 아닌데 `end_emergency` 수신 |
| `event_mismatch` | `end_emergency`의 `event_id`가 현재 진행 중 사고와 다름 |
| `internal_error` | 로봇 명령 핸들러 내부 예외 |

---

## 3. `POST /api/robot/events`

응급 사고의 생명주기(시작 → 접근/탐색 → 발견/미발견 → 평가 갱신/격상 → 촬영 완료 → 종료) 이벤트를 전송합니다.

### 3-1. ID 발급 및 신뢰성/재전송 규칙

- **`event_id`**: 로봇이 발급 (`evt-YYYYMMDD-NNNN`, `~/.tb3/event_ids.json`에 날짜별 순번 영속 저장).
- **`message_id`**: `{event_id}-{NN}` (사고 내 `01`부터 1씩 증가). 멱등성 키.
- **FIFO 영속 큐**: `~/.tb3/outbox.db`(SQLite)에 저장해 앞 이벤트가 ACK될 때까지 뒤 이벤트를 대기시킵니다(프로세스 재시작 시 이어서 전송, 24시간 초과 항목 만료 폐기).
- **HTTP 응답 코드별 로봇 동작**:

| 서버 응답 | 로봇 동작 | 서버 구현 요구사항 |
|-----------|-----------|-------------------|
| `200`, `201` | ACK 완료 → 큐에서 삭제, 다음 이벤트 전송 | 같은 `message_id` + **동일 본문** 재전송 시 중복 저장하지 않고 `200` 반환 |
| `422`, `429`, `5xx`, 네트워크/타임아웃 | 즉시 3회(0.3초 간격) 재시도 → 지수 백오프(`1→2→4→최대 10초`) | 미등록 `event_id`의 후속 이벤트에는 `422` 반환 |
| `400`, `401`, `403`, `409` | 재시도 없이 폐기(drop) | 같은 `message_id` + **다른 본문**이면 `409` 반환 |

> **큐 막힘 방지 규칙**: `emergency_started`가 영구 거절(`400` 등)되거나, 후속 이벤트가 `422`를 `60초` 넘게 연속 받으면 로봇은 해당 `event_id`의 남은 이벤트를 자동 폐기합니다.

### 3-2. Request Body (`application/json`)

```json
{
  "event_id": "evt-20261222-0001",
  "message_id": "evt-20261222-0001-01",
  "robot_id": "tb3-01",
  "ts": "2026-12-22T14:41:02.350+09:00",
  "type": "emergency_started",
  "source": "activity_alarm",
  "severity": "suspected",
  "abnormal_type": "unresponsive",
  "mode": "emergency",
  "map_id": "home-01",
  "pose": { "x": 0.185, "y": -0.170, "yaw": 0.012 },
  "room": "living",
  "target": null,
  "evidence": null,
  "detail": null
}
```

#### 공통 필드 명세

| 필드 | 타입 | 허용값 / 설명 |
|------|------|---------------|
| `event_id` | string | `^evt-\d{8}-\d{4}$` |
| `message_id` | string | `^{event_id}-\d{2}$` |
| `robot_id` | string | 로봇 ID |
| `ts` | string | ISO 8601 + offset (ms) |
| `type` | string | `"emergency_started"` \| `"arrived"` \| `"nav_failed"` \| `"person_found"` \| `"person_not_found"` \| `"assessment_updated"` \| `"capture_done"` \| `"emergency_ended"` |
| `source` | string | `"robot_camera"` \| `"mmwave"` \| `"watch"` \| `"manual"` \| `"simulation"` \| `"activity_alarm"` |
| `severity` | string | `"suspected"` \| `"emergency"` \| `"unknown"` |
| `abnormal_type` | string | `"fall_suspected"` \| `"abnormal_posture"` \| `"unresponsive"` \| `"help_requested"` \| `"unknown"`<br>*(현재 로봇은 `source == "activity_alarm"`이면 `"unresponsive"`, 그 외 `"fall_suspected"` 전송)* |
| `mode` | string | 진행 중 이벤트는 `"emergency"`, `emergency_ended`는 복귀 모드(`"idle"` 또는 `"patrol"`) |
| `map_id` | string | 맵 ID |
| `pose` | object \| null | `{"x": float, "y": float, "yaw": float}` 또는 `null` |
| `room` | string \| null | 로봇 방 이름 (`pose == null`이면 `null`) |
| `target` | object \| null | 대상/추정 사람 좌표 `{"x": float, "y": float}` 또는 `null` |
| `evidence` | object \| null | `{"posture": "lying"\|"sitting"\|"standing"\|"unknown", "surface": "floor"\|"furniture"\|"unknown", "activity": "stationary"\|"moving"\|"unknown", "voice_response": "unknown"}` |
| `detail` | object \| null | 이벤트별 부가 정보 (아래 표 참조) |

### 3-3. 이벤트 `type`별 상세 규칙

| `type` | 발생 시점 | `evidence` | `detail` |
|--------|-----------|------------|----------|
| `emergency_started` | 응급 시작 | `robot_camera`만 **필수**.<br>`simulation`, `mmwave`, `activity_alarm`은 **`null`** *(서버 400 주의!)* | 항상 **`null`** (`stream_id`는 아래 이벤트로 이동) |
| `arrived` | 접근점 도착 | `null` | `source`가 `simulation` 또는 `mmwave`이고 영상 송출이 시작되면 `{"stream_id": "<event_id>"}`, 그 외 `null` |
| `nav_failed` | 접근점 이동 실패 | `null` | `null` |
| `person_found` | 카메라로 사람 확정 검출 | **필수** | 바닥 발견(가구 위·침대 구역·`no_photo_rooms` 제외)으로 영상 송출이 시작되면 `{"stream_id": "<event_id>"}`, 그 외 `null` |
| `person_not_found` | 전체 탐색 후 미발견 | `null` | 해당 항목만 포함, 없으면 `null`:<br>- `reason`: `"too_dark"` (어두워서 관찰 불가)<br>- `checked_rooms`: 탐색한 지점 문자열 배열 (예: `["bedroom", "bedroom:bed"]` 또는 `["living", "bedroom"]` — **방 이름 외 세부 지점 키도 올 수 있으므로 자유 문자열 배열로 허용 필요**) |
| `assessment_updated` | ① 확인 후 자세 변경 3초 지속<br>② 바닥 누움+정지 10초 → `severity="emergency"` 격상<br>③ 응급 중 로봇 재시작 복구 | **필수** (재시작 복구 시 4개 항목 모두 `"unknown"`) | ① 자세 변경: `null`<br>② 격상 시 미송출 상태였다면 `{"stream_id": "<event_id>"}`<br>③ 재시작 복구: `{"reason": "robot_restarted"}` (+ 재시작 전 송출 중이었으면 `"stream_id": "<event_id>"`) |
| `capture_done` | 사진 촬영 종료/중단/생략 | `null` | `{"total": int, "reason": string \| null}` (아래 표) |
| `emergency_ended` | `end_emergency` 명령 또는 재시작 시 1시간 초과 사고 정리 | `null` | 정상 종료: `null` (`severity`는 사고의 마지막 값 유지)<br>오래된 사고 정리: `{"reason": "robot_restarted_stale"}` |

#### `capture_done.detail.reason` 값

| 값 | 의미 |
|----|------|
| `null` | 정상 촬영 완료 |
| `"face_not_visible"` | 얼굴 미확인 (얼굴 없는 최고 신뢰도 사진 업로드) |
| `"person_not_visible"` | 유효 사진 0장 또는 사람 위치 추정 불가 |
| `"some_angles_unsafe"` | 일부 추가 각도 자리가 장애물로 막힘 |
| `"time_limit"` | 촬영 시간 상한(60초) 도달 |
| `"emergency_ended"` | 촬영 중 응급 종료 명령 수신 |
| `"person_not_found"` | 사람 미발견 상태로 종료 (`total: 0`) |
| `"privacy_zone"` | 사진 금지 방(`no_photo_rooms`, 예: `bathroom`)에서 발견 (`total: 0`) |

> **서버 측 필수 확인 사항**:
> - `detail.stream_id`는 `emergency_started`가 아니라 **`arrived` / `person_found` / `assessment_updated` 중 처음 실린 이벤트**에서 읽어 사고의 스트림 ID로 저장해야 합니다.
> - `emergency_started`에서 `source == "activity_alarm"`을 허용하고, `evidence == null`을 허용해야 합니다.

---

## 4. `POST /api/robot/captures`

사람 확인 후 촬영한 현장 JPEG 사진과 메타데이터를 `multipart/form-data`로 업로드합니다.

### 4-1. 전송·재전송 규칙

- **순서 게이트**: 해당 사고의 `emergency_started`가 ACK되기 전에는 업로드를 보류합니다.
- **응답 코드별 동작**:
  - `200`, `201`: 완료 → 큐에서 삭제 (중복 `capture_id` 재전송 시 중복 저장 없이 `200` 반환 기대).
  - `400`, `401`, `403`, `409`: 영구 실패 → 재시도 없이 폐기.
  - `422`(미등록 `event_id`), `429`, `5xx`, 네트워크/타임아웃: 초기 `30초` 동안 백오프(`1→2→4→최대 8초`) 재시도 후 SQLite 큐에 보관하여 `30초`마다 또는 이벤트 서버 복구 시 즉시 재시도(보관 사진이 새 사진 업로드를 막지 않음).

### 4-2. Request (`multipart/form-data`)

| 파트 이름 | Content-Type | 파일명 | 내용 |
|-----------|--------------|--------|------|
| `meta` | `application/json` | 없음 | 메타데이터 JSON 문자열 |
| `image` | `image/jpeg` | `<capture_id>.jpg` | **640×480 JPEG** (품질 80) |

#### `meta` JSON 예시

```json
{
  "event_id": "evt-20261222-0001",
  "capture_id": "550e8400-e29b-41d4-a716-446655440000",
  "robot_id": "tb3-01",
  "ts": "2026-12-22T14:41:18.420+09:00",
  "seq": 1,
  "total": null,
  "pose": { "x": -1.720, "y": -0.210, "yaw": 1.850 },
  "room": "bedroom",
  "detection": {
    "detected": true,
    "confidence": 0.872,
    "bbox": [180, 210, 420, 390]
  }
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `event_id` | string | 소속 사고 ID |
| `capture_id` | string | UUID v4 (중복 업로드 방지 키) |
| `robot_id` | string | 로봇 ID |
| `ts` | string | ISO 8601 + offset (ms) |
| `seq` | integer | 사고 내 사진 순번 (1부터) |
| `total` | null | 업로드 시점엔 총 장수 미확정이므로 항상 `null` (`capture_done.detail.total`이 최종 장수) |
| `pose` | object \| null | 촬영 시점 로봇 위치 `{"x", "y", "yaw"}` |
| `room` | string \| null | 촬영 시점 로봇 방 |
| `detection` | object | `{"detected": bool, "confidence": float\|null, "bbox": [x1,y1,x2,y2]\|null}` (640×480 기준 픽셀)<br>**YOLO 는 못 보고 VLM 으로만 확인한 사진**(침대 위 사람 등)은 `detected: true, confidence: null, bbox: null` |

---

## 5. 실시간 영상 스트리밍 (MediaMTX / WebRTC)

- **내부 송출**: 로봇 노트북 `ffmpeg`(H.264, `ultrafast`/`zerolatency`, 800kbps) → `rtsp://127.0.0.1:8554/<stream_id>`
- **관제 시청 URL**: `http://<로봇노트북IP>:8889/<stream_id>` (`<iframe>` 삽입 가능, 방화벽 `8889/tcp`, `8189/udp` 개방 필요)
- **`stream_id`**: 해당 사고의 `event_id`와 동일.
- **송출 시작/종료 (사생활 보호 규칙)**:
  - **시작**: `arrived`(경로 A: `simulation`/`mmwave`), 바닥 `person_found`(가구 위·침대 구역·`no_photo_rooms` 제외), `assessment_updated`(`severity="emergency"` 격상 또는 재시작 전 송출 복구) 중 최초 시점에 시작하며 해당 이벤트 `detail.stream_id`로 전달.
  - **종료**: `end_emergency` 처리 시 즉시 중단.

---

## 6. 시연 시나리오별 API 흐름 (12/22 최신 운영 기준)

현재 실물 운영(`demo_real.yaml`)은 **평소 HOME 대기(`idle_behavior: dock`, `path_b_enabled: false`)** 기준입니다.

### ① 빈집/미발견 확인 (`check_resident`)
1. 로봇 `heartbeat`: `mode="idle"`, `docked=true`
2. 서버 → `heartbeat` 응답: `command="check_resident"`
3. 로봇: `command_result(completed)` + `events(emergency_started, source="activity_alarm", abnormal_type="unresponsive", severity="suspected", target=null, evidence=null, detail=null)`
4. 침실 탐색 후 미발견 → `events(person_not_found, detail={"checked_rooms": ["bedroom", "bedroom:bed"]})` *(영상 없음)*
5. 서버 → `heartbeat` 응답: `command="end_emergency"`
6. 로봇: `events(capture_done, detail={"total":0, "reason":"person_not_found"})` + `events(emergency_ended, mode="idle")` → HOME 복귀(`docked=true`)

### ② 복약 배달 (`medication_reminder` / `deliver_medication`)
1. 로봇 `heartbeat`: `mode="idle"`, `docked=true` → 서버가 약품 적재 후 명령 발행
2. 서버 → `heartbeat` 응답: `command="medication_reminder"`, `command_id="cmd-010"`
3. 로봇 `heartbeat`: `command_result(completed)` + `medication={"command_id":"cmd-010", "state":"delivering"}` *(mode는 계속 `"idle"`)*
4. 서버 → `heartbeat` 응답: `ack_command_id="cmd-010"`, `command="none"`
5. 사람 확인·근접 정차·음성 안내 → 로봇 `heartbeat`: `medication={"command_id":"cmd-010", "state":"delivered"}` *(미발견 시 `"person_not_seen"`)*
6. 15초 대기 → 후진 → HOME 복귀 → 로봇 `heartbeat`: `docked=true`, `medication` 마지막 값 유지

### ③ 침실 바닥 낙상 / 가려진 낙상자 탐색 (`check_resident` 또는 `simulate_mmwave`)
1. 서버 → `heartbeat` 응답: `command="check_resident"` *(또는 `simulate_mmwave` + `parameters: {x, y}`)*
2. 로봇: `command_result(completed)` + `events(emergency_started)`
3. 탐색/재탐색 → 바닥 사람 확인:
   - `events(person_found, evidence={posture:"lying", surface:"floor", ...}, detail={"stream_id": "<event_id>"})` → **관제 영상 시작**
   - `POST /api/robot/captures` (1장 이상)
   - 바닥 누움+정지 10초 확인 시 `events(assessment_updated, severity="emergency", evidence={...})`
   - `events(capture_done, detail={"total": N, "reason": ...})`
   - *(만약 침대/가구 위에서 발견되면 `surface="furniture"`, `detail=null`(영상 없음), 사진 1장 후 `capture_done`)*
4. 서버 → `heartbeat` 응답: `command="end_emergency"` → 영상 종료 + `events(emergency_ended, mode="idle")` → HOME 복귀(`docked=true`)

### ④ 응급 중 로봇 재시작 복구
- 1시간 이내 재시작: 새 `boot_id` + 기존 `event_id`로 `heartbeat` 재개 → `events(assessment_updated, evidence=all "unknown", detail={"reason":"robot_restarted", "stream_id": ...})`
- 1시간 초과 재시작: `events(emergency_ended, detail={"reason":"robot_restarted_stale"})`

---

## 7. Mock 서버 → 실서버 전환 체크리스트

1. **로봇 노트북 설정 (`~/tb3_demo/robot_demo.yaml`)**:
   ```yaml
   tb3_robot:
     ros__parameters:
       server_url: http://<실서버IP>:<포트>
       idle_behavior: dock
   ```
   - `tools/real/up.sh` 실행 시 `robot_demo.yaml`이 마지막에 덮어써지므로 로컬 Mock(`127.0.0.1:8080`) 대신 실서버로 연결됩니다.
2. **인증 토큰**: 로봇 노트북 환경변수 `export TB3_SERVER_TOKEN=<실서버토큰>` 설정 (예: `dev-tb3-01-token`).
3. **시계 동기화**: 로봇 노트북과 실서버 모두 NTP 동기화 확인 (`bash tools/real/preflight.sh`로 서버 연결·시계 오차 자동 점검 가능).
4. **영상 중계**: 관제 서버 설정에 로봇 노트북 IP 등록(`http://<로봇노트북IP>:8889/<stream_id>`), 로봇 노트북 방화벽 `8889/tcp`, `8189/udp` 허용.
5. **DB 초기화 주의**: 실서버 DB를 초기화해 `command_id`가 `cmd-001`부터 다시 시작되면 로봇 프로세스도 재시작해야 합니다(중복 실행 방지 캐시 초기화).
6. **사고 번호 충돌 주의**: 같은 날 다른 PC(시뮬 등)와 실물 로봇 PC가 같은 실서버에 붙으면 `evt-YYYYMMDD-0001`이 겹쳐 `409`가 발생할 수 있으므로 `~/.tb3/event_ids.json`의 번호를 이어서 맞춰 주세요.

---

## 8. mmWave 센서 → 로봇 TCP 소켓 (경로 A 실센서 입력, 12/23 추가)

데모 버튼(`simulate_mmwave`)은 서버를 거쳐 heartbeat 응답으로 오므로 최대 1초(heartbeat 주기)가 늦습니다. 실제 mmWave 센서는 같은 공유기 안의 **로봇 노트북 TCP 소켓에 직접** 붙어 쓰러진 좌표를 보냅니다. 로봇이 listen(서버) 쪽입니다. 구현 `tb3_core/mmwave_link.py`, 센서 흉내 `tools/mmwave/mmwave_sim.py`.

- 주소: `tcp://<로봇노트북IP>:9100` (`mmwave_socket_port`), 동시 연결 최대 4개, 한 연결로 여러 메시지 가능
- 형식: **한 줄에 JSON 하나** (UTF-8, `\n` 끝, 한 줄 최대 4096바이트). 받은 줄마다 한 줄로 응답
- 인증: `mmwave_token`(또는 env `TB3_MMWAVE_TOKEN`)을 설정하면 `fall` 메시지의 `token` 이 같아야 함 (`ping` 은 토큰 없이)
- 처리: 소켓 스레드는 큐에 넣기만 하고, 로봇 노드 타이머(0.2초)가 꺼내 경로 A 를 시작 → `emergency_started(source="mmwave", abnormal_type="fall_suspected", severity="suspected", target={x,y}, evidence=null)`. 이후 흐름(접근 → `arrived`(영상 시작) → `person_found` → 사진 → 격상)은 `simulate_mmwave` 와 같습니다.

센서 → 로봇
```json
{"type": "fall", "msg_id": "mmw01-000123", "sensor_id": "mmw-01", "x": -1.95, "y": 0.05, "ts": "2026-12-23T09:44:10.014+09:00", "token": "<설정했을 때만>"}
{"type": "ping"}
```

로봇 → 센서
```json
{"type": "ack", "msg_id": "mmw01-000123", "status": "accepted", "event_id": "evt-20261223-0003", "error": null}
{"type": "pong"}
```

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `type` | string | Y | `"fall"` \| `"ping"` |
| `msg_id` | string | fall 필수 | 센서가 정하는 고유 ID (최대 64자). **재전송 시 같은 값** → 로봇이 중복 실행하지 않음 (최근 200개 기억) |
| `sensor_id` | string | 선택 | 센서 이름 (로그용) |
| `x`, `y` | number | fall 필수 | 쓰러진 위치, `map` 좌표계 (m) |
| `ts` | string | 선택 | 센서 감지 시각 ISO 8601 (로그용) |
| `token` | string | 설정 시 | 위 인증 참고 |

| `status` | 의미 | 센서가 할 일 |
|----------|------|--------------|
| `accepted` | 응급 시작. `event_id` 에 사고 ID | 끝 |
| `rejected` | 실행 안 함. `error`: `busy_emergency`(이미 응급 중) / `target_out_of_map` / `nav2_unavailable` / `invalid_message` / `unauthorized` / `line_too_long` / `internal_error` | 재전송하지 않음 |
| `duplicate` | 같은 `msg_id` 를 이미 처리함. 처음 결과의 `event_id`·`error` 를 그대로 돌려줌 | 끝 |
| `timeout` | 로봇이 3초 안에 처리 못 함 | 같은 `msg_id` 로 다시 보내면 결과를 받음 |

실측 (12/23 Gazebo + Mock 서버): ping 왕복 중앙값 0.02ms, `fall` 송신 → `ack(accepted)` 42~167ms, 송신 → 서버의 `emergency_started` 수신 0.04~0.17초 (3회). 같은 `msg_id` 재전송 → `duplicate`, 출동 1회.
