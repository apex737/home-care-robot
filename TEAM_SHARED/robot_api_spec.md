# 로봇 ↔ API 서버 통신 명세서 (현재 구현 기준)

> 기준 시점: 2026-12-21  
> 기준 소스코드: `ros2_ws/src/tb3_core/tb3_core/` (`robot_node.py`, `http_sender.py`, `heartbeat.py`, `events.py`, `captures.py`, `emergency.py`, `outbox.py`, `streamer.py`), `ros2_ws/src/tb3_core/config/robot.yaml`

---

## 1. 개요 및 공통 규약

로봇 코어 노드(`tb3_robot`)는 API 서버(`server_url`)와 아래 **3개의 HTTP POST 엔드포인트**로 통신하며, 응급 시 실시간 영상은 노트북의 **MediaMTX(WebRTC)** 를 통해 관제 화면으로 중계합니다.

| 구분 | Method & Path | Content-Type | 전송 주기 / 방식 | 타임아웃 | 영속 큐 |
|------|---------------|--------------|------------------|----------|---------|
| 상태 보고 & 명령 수신 | `POST /api/robot/heartbeat` | `application/json` | 1.0초 주기, 재전송 없음(최신 1건만 유지) | 1.0초 | 없음 |
| 응급 이벤트 전송 | `POST /api/robot/events` | `application/json` | 이벤트 발생 시, FIFO 순서 보장·재전송 | 2.0초 | `~/.tb3/outbox.db` |
| 현장 사진 업로드 | `POST /api/robot/captures` | `multipart/form-data` | 사람 확인 시, `emergency_started` ACK 후 전송 | 5.0초 | `~/.tb3/outbox.db` |
| 실시간 영상 중계 | WebRTC `http://<노트북IP>:8889/<stream_id>` | H.264 / WebRTC | 응급 중 조건 충족 시 시작, 종료 시 중단 | — | — |

### 공통 헤더 및 설정

- **Base URL**: `robot.yaml`의 `server_url` (기본 `http://127.0.0.1:8080`, 실연동 시 `~/tb3_demo/robot_demo.yaml`로 덮어씀)
- **인증 헤더** (3개 API 모두 포함):
  ```http
  Authorization: Bearer <token>
  ```
  - 토큰 우선순위: 환경변수 `TB3_SERVER_TOKEN` → 없으면 `robot.yaml`의 `token` (기본 `dev-token`, 서버 시드 기준 `dev-tb3-01-token`)
- **시각 형식**: ISO 8601 + 타임존 오프셋, 밀리초 포함 (기본 `Asia/Seoul`, 예: `2026-12-21T16:40:00.123+09:00`). 서버 응답 `expires_at`의 `Z` 표기도 허용.
- **좌표계**: ROS `map` 좌표계 (`x`, `y`: m / `yaw`: rad, 소수점 3자리 반올림).
- **시계 동기화 주의**: 로봇은 로컬 시계로 명령의 `expires_at`을 판정하므로 서버와 1분 이상 어긋나면 명령이 만료(`failed/expired`) 처리됩니다.

---

## 2. `POST /api/robot/heartbeat`

로봇의 현재 상태를 주기적으로 보고하고, 응답 JSON을 통해 서버 → 로봇 명령 및 직전 명령 결과 ACK를 받습니다.

### 2-1. 전송 정책

- **주기**: `heartbeat_period` = `1.0`초 (기본)
- **재전송 없음**: 이전 요청이 진행 중일 때 새 heartbeat가 생성되면 대기 중인 이전 heartbeat를 버리고(`dropped`) 최신 1건만 전송합니다.
- **시퀀스(`seq`)**: 프로세스 기동 시 새 `boot_id`(8자리 hex)가 발급되고 `seq`는 1부터 매 생성마다 1씩 증가합니다(전송 실패해도 증가). 서버는 같은 `boot_id`에서 오래된 `seq`를 무시해야 합니다.

### 2-2. Request Body (`application/json`)

```json
{
  "robot_id": "tb3-01",
  "boot_id": "a1b2c3d4",
  "seq": 42,
  "ts": "2026-12-21T16:40:00.120+09:00",
  "mode": "idle",
  "event_id": null,
  "map_id": "home-01",
  "pose": { "x": -0.400, "y": -0.810, "yaw": -1.571 },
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

#### 필드 상세

| 필드 | 타입 | 필수 | 허용값 / 설명 |
|------|------|------|---------------|
| `robot_id` | string | Y | 로봇 식별자 (기본 `"tb3-01"`) |
| `boot_id` | string | Y | 프로세스 실행별 고유 8자리 hex UUID |
| `seq` | integer | Y | 해당 `boot_id` 내 1부터 단조 증가 |
| `ts` | string | Y | 생성 시각 (ISO 8601, ms, offset) |
| `mode` | string | Y | `"patrol"` \| `"emergency"` \| `"charging"` \| `"idle"` \| `"error"` |
| `event_id` | string \| null | Y | `mode == "emergency"`일 때만 `"evt-YYYYMMDD-NNNN"`, 그 외 `null` |
| `map_id` | string | Y | 맵 식별자 (기본 `"home-01"`) |
| `pose` | object \| null | Y | `{ "x": float, "y": float, "yaw": float }` (위치 추정 불가 시 `null`) |
| `room` | string \| null | Y | 현재 로봇이 속한 방 이름 (`"living"`, `"bedroom"` 등). `pose == null`이면 반드시 `null` |
| `nav_state` | string | Y | `"idle"` \| `"moving"` \| `"arrived"` \| `"failed"` |
| `battery` | float \| null | Y | `0.0` ~ `1.0` (OpenCR `/battery_state` 기반, 시뮬 등 미수신 시 `null`) |
| `person` | object | Y | 아래 `person` 상세 표 참조 |
| `modules` | object | Y | 키: `camera`, `navigation`, `pose_detection`, `microphone`, `speaker`<br>값: `"ok"` \| `"error"` \| `"unknown"` (`microphone`, `speaker`는 현재 항상 `"unknown"`) |
| `command_result` | object \| null | Y | 직전 명령 처리 결과 `{ "command_id": string, "status": "completed"\|"failed", "error": string\|null }` (ACK 받을 때까지 매 heartbeat 재보고) |
| `docked` | boolean | Y | HOME(독) 벽 앞 정차 여부. 서버는 `true`일 때 약품 적재 가능 |
| `medication` | object \| null | Y | 복약 배달 상태 `{ "command_id": string, "state": string }` 또는 `null`(부팅 후 배달 이력 없음). 마지막 상태를 다음 배달까지 계속 유지 |

#### `person` 객체 상세

| 필드 | 타입 | 허용값 / 설명 |
|------|------|---------------|
| `detected` | boolean \| null | `true`(확정 검출), `false`(유효 관찰·미발견), `null`(관찰 불가) |
| `confidence` | float \| null | 창 내 검출 신뢰도 중앙값 (0.0~1.0), 미검출·불가 시 `null` |
| `room` | string \| null | 사람 바닥 투영 위치의 방(투영 불가 시 로봇 방), 미검출 시 `null` |
| `posture` | string | `"lying"` \| `"sitting"` \| `"standing"` \| `"unknown"` |
| `activity` | string | `"stationary"` \| `"moving"` \| `"unknown"` |
| `observation_quality` | string | `"valid"` \| `"occluded"` \| `"unavailable"` |
| `observed_at` | string \| null | 관찰 시각 (ISO 8601) 또는 `null` |

> **특수 규칙 (`robot_node.py`)**:
> 1. `docked == true`일 때는 카메라가 벽을 보므로 `person`을 강제로 관찰 불가(`detected: null, observation_quality: "unavailable"`)로 보냅니다.
> 2. `mode == "emergency"`에서 아직 해당 사고의 `person_found` 이벤트를 보내기 전에는 화면 불일치 방지를 위해 `detected: true`여도 `detected: false, posture: "unknown", activity: "unknown"`으로 낮춰 보냅니다.

#### `medication.state` 허용값

| 값 | 의미 |
|----|------|
| `"delivering"` | 명령 접수 ~ 할머니 자리에서 사람 확인 및 음성 안내 전 |
| `"delivered"` | 사람 확인 후 음성 안내 재생 완료 (15초 대기·HOME 복귀 중·복귀 후에도 다음 배달 전까지 유지) |
| `"person_not_seen"` | 도착 후 360° 탐색해도 사람 미발견 → 안내 없이 복귀 (응급 아님) |
| `"aborted"` | 전달 완료 전 응급 발생 또는 주행 실패로 중단 |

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
  "command": "simulate_mmwave",
  "event_id": null,
  "expires_at": "2026-12-21T07:41:00.000Z",
  "parameters": { "x": -0.5, "y": 0.5 },
  "ack_command_id": null
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `ack_command_id` | string \| null | 로봇이 보낸 `command_result.command_id` 수신 확인. 일치하면 로봇이 `command_result` 재보고를 중단 |
| `command` | string | `"none"` 또는 아래 지원 명령명 |
| `command_id` | string | 명령 고유 ID (`command != "none"`일 때 필수, 없으면 무시). 로봇은 최근 200개를 기억해 중복 실행 방지 |
| `event_id` | string \| null | `end_emergency` 시 대상 사고 ID(지정 시 진행 중인 `event_id`와 일치해야 함) |
| `expires_at` | string \| null | 명령 만료 시각 (ISO 8601). 현재 시각이 지났으면 실행하지 않고 `failed(expired)` 보고 |
| `parameters` | object \| null | 명령별 추가 파라미터 |

### 2-4. 서버 → 로봇 지원 명령 목록

| `command` | `parameters` / 필드 | 로봇 동작 | 즉시 `command_result` |
|-----------|---------------------|-----------|------------------------|
| `simulate_mmwave` | `parameters: {"x": float, "y": float}` | 순찰·복약·독 대기 중단 → `emergency_started(source="simulation", severity="suspected")` → 좌표 0.7m 앞 접근점 이동·탐색 | 접수 즉시 `completed` |
| `check_resident` | 없음 (`{}` 또는 `null`) | 순찰·복약·독 대기 중단 → `emergency_started(source="activity_alarm", severity="suspected", abnormal_type="unresponsive", target=null)` → `check_rooms` 순회 탐색 | 접수 즉시 `completed` |
| `medication_reminder`<br>`deliver_medication` | `parameters` 선택 (로그에만 기록, 로봇은 설정된 `med_spot`으로 이동) | `docked == true`일 때만 접수 → 독 후진 이탈 → 할머니 자리 0.7m 앞 이동 → 사람 확인·음성 안내 → 15초 대기 → HOME 복귀 (`mode`는 `"idle"` 유지) | 접수 즉시 `completed` (진행은 `medication` 필드로 보고) |
| `end_emergency` | `event_id` (선택, 주면 일치 검사) | 촬영 중단·영상 송출 종료 → `emergency_ended` 발행 → `idle_behavior`에 따라 HOME 복귀(`idle`) 또는 순찰(`patrol`) 재개 | 처리 후 `completed` |

> `medication_reminder`와 `deliver_medication`은 동일한 핸들러로 동작합니다.

### 2-5. `command_result.error` 전체 코드표 (`status == "failed"`)

`error` 문자열은 서버 검증(400 방지)을 위해 로봇 측에서 **최대 100자**로 절단됩니다.

| `error` 코드 | 발생 조건 |
|--------------|-----------|
| `expired` | 수신 시점에 이미 `expires_at` 경과 |
| `busy_emergency` | `mode == "emergency"` 중 `end_emergency` 외 다른 명령 수신 |
| `unsupported_command` | 로봇이 알지 못하는 `command` 이름 |
| `invalid_parameters` | `simulate_mmwave`의 `parameters.x` 또는 `y`가 없거나 숫자가 아님 |
| `target_out_of_map` | `simulate_mmwave` 좌표가 맵의 어떤 방(`rooms`)에도 속하지 않음 |
| `nav2_unavailable` | NAV2 액션 서버 미준비 |
| `no_rooms_to_check` | `check_resident` 시 `check_rooms`에 유효한 방 목표가 없음 |
| `not_docked` | `medication_reminder` / `deliver_medication` 시 `docked == false` |
| `no_med_spot` | rooms 파일에 `med_spot` 미설정 |
| `not_in_emergency` | 응급 모드가 아닌데 `end_emergency` 수신 |
| `event_mismatch` | `end_emergency`의 `event_id`가 진행 중 사고 ID와 불일치 |
| `internal_error` | 명령 핸들러 내부 예외 발생 |

---

## 3. `POST /api/robot/events`

응급 사고의 시작·진행·종료 타임라인 이벤트를 전송합니다.

### 3-1. ID 발급 및 전송/재전송 정책

- **`event_id`**: 로봇이 발급, 형식 `evt-YYYYMMDD-NNNN` (날짜별 0001부터, `~/.tb3/event_ids.json`에 영속 저장).
- **`message_id`**: `{event_id}-{NN}` (사고 내 01부터 1씩 증가). 멱등성 키로 사용.
- **순서 보장 (FIFO)**: SQLite 큐(`~/.tb3/outbox.db`) 맨 앞 이벤트가 ACK될 때까지 다음 이벤트는 대기합니다. 프로세스 재시작 시 미전송 건을 이어서 전송하며, 생성 후 `outbox_max_age_sec`(기본 86,400초 = 24시간) 초과 항목은 만료 폐기합니다.
- **응답 코드별 처리**:
  - `200`, `201`: ACK → 큐에서 제거, 다음 이벤트 전송. (중복 `message_id` 재전송 시 서버는 저장하지 않고 `200` 반환 기대)
  - `422`, `429`, `5xx`, 네트워크/타임아웃 오류: 일시 실패 → 즉시 3회(0.3초 간격) 재시도 후 지수 백오프(`1s → 2s → 4s → 최대 10s`)로 계속 재시도.
  - `400`, `401`, `403`, `409`: 영구 실패 → 재시도 없이 폐기(drop).
  - **죽은 사고 차단 규칙**: `emergency_started`가 영구 거절(400 등)되거나, 후속 이벤트가 `422`를 `60초` 넘게 연속 수신하면 해당 `event_id`의 남은 이벤트들을 모두 폐기하여 큐 막힘을 방지합니다.

### 3-2. Request Body (`application/json`)

```json
{
  "event_id": "evt-20261221-0001",
  "message_id": "evt-20261221-0001-01",
  "robot_id": "tb3-01",
  "ts": "2026-12-21T16:41:02.350+09:00",
  "type": "emergency_started",
  "source": "simulation",
  "severity": "suspected",
  "abnormal_type": "fall_suspected",
  "mode": "emergency",
  "map_id": "home-01",
  "pose": { "x": -0.400, "y": -0.810, "yaw": -1.571 },
  "room": "living",
  "target": { "x": -0.500, "y": 0.500 },
  "evidence": null,
  "detail": null
}
```

#### 공통 필드 상세

| 필드 | 타입 | 허용값 / 설명 |
|------|------|---------------|
| `event_id` | string | `^evt-\d{8}-\d{4}$` |
| `message_id` | string | `^{event_id}-\d{2}$` (01부터 순번) |
| `robot_id` | string | 로봇 식별자 (기본 `"tb3-01"`) |
| `ts` | string | 이벤트 생성 시각 (ISO 8601, ms, offset) |
| `type` | string | `"emergency_started"` \| `"arrived"` \| `"nav_failed"` \| `"person_found"` \| `"person_not_found"` \| `"assessment_updated"` \| `"capture_done"` \| `"emergency_ended"` |
| `source` | string | `"robot_camera"` \| `"mmwave"` \| `"watch"` \| `"manual"` \| `"simulation"` \| `"activity_alarm"` |
| `severity` | string | `"suspected"` \| `"emergency"` \| `"unknown"` |
| `abnormal_type` | string | `"fall_suspected"` \| `"abnormal_posture"` \| `"unresponsive"` \| `"help_requested"` \| `"unknown"`<br>*(현재 로봇은 `source=="activity_alarm"`이면 `"unresponsive"`, 그 외 `"fall_suspected"` 발행)* |
| `mode` | string | 진행 중 이벤트는 `"emergency"`, `emergency_ended`는 복귀 모드(`"idle"` 또는 `"patrol"`) |
| `map_id` | string | 맵 식별자 |
| `pose` | object \| null | 이벤트 시점 로봇 위치 `{ "x", "y", "yaw" }` |
| `room` | string \| null | 이벤트 시점 로봇 방 (`pose == null`이면 `null`) |
| `target` | object \| null | 대상/추정 사람 좌표 `{ "x", "y" }` (활동 미감지 탐색 시작 등 좌표 미확정 시 `null`) |
| `evidence` | object \| null | `{ "posture": string, "surface": "floor"\|"furniture"\|"unknown", "activity": "stationary"\|"moving"\|"unknown", "voice_response": "unknown" }` |
| `detail` | object \| null | 이벤트별 부가 정보 (아래 표 참조) |

### 3-3. 이벤트 타입별 페이로드 상세

| `type` | 발생 시점 | `evidence` | `detail` |
|--------|-----------|------------|----------|
| `emergency_started` | 응급 시작 (경로 A/B, 활동 미감지) | 경로 B(`robot_camera`)는 **필수**.<br>`simulation`, `mmwave`, `activity_alarm`은 `null` | 항상 `null` (`stream_id`는 아래 이벤트로 이동) |
| `arrived` | 경로 A(또는 방 탐색 중 사람 발견 후) 접근점 도착 | `null` | `source`가 `simulation` 또는 `mmwave`이고 영상 송출 시작 시 `{"stream_id": "<event_id>"}`, 그 외 `null` |
| `nav_failed` | 접근점 이동 실패 (다음 후보 재시도) | `null` | `null` |
| `person_found` | 카메라로 사람 확정 검출 | **필수** (`posture`, `surface`, `activity`, `voice_response`) | 바닥 발견(가구 위·침대 구역·`no_photo_rooms` 제외)으로 영상 송출 시작 시 `{"stream_id": "<event_id>"}`, 그 외 `null` |
| `person_not_found` | 모든 접근점/방·360° 탐색 후 사람 미발견 | `null` | 해당 항목이 있을 때만 키 포함, 없으면 `null`:<br>- `reason`: `"too_dark"` (탐색 중 50% 초과 어두움)<br>- `checked_rooms`: `["living", "bedroom"]` (활동 미감지 방 탐색 시) |
| `assessment_updated` | ① 확인 후 자세 변화 3초 지속<br>② 바닥 누움+정지 10초 확인 → `severity="emergency"` 격상<br>③ 응급 중 로봇 재시작 복구 | **필수** (재시작 복구 시 4개 항목 모두 `"unknown"`) | ① 자세 변화: `null`<br>② 격상 시 영상이 아직 안 켜졌으면 `{"stream_id": "<event_id>"}`<br>③ 재시작 복구: `{"reason": "robot_restarted"}` (+ 재시작 전 송출 중이었으면 `"stream_id": "<event_id>"`) |
| `capture_done` | 사진 촬영 세션 종료 (정상/중단/생략) | `null` | `{"total": int, "reason": string \| null}` (아래 `reason` 표 참조) |
| `emergency_ended` | `end_emergency` 명령 또는 재시작 시 1시간 초과 사고 정리 | `null` | 정상 종료: `null` (`severity`는 그 사고의 마지막 값)<br>오래된 미종료 사고 정리: `{"reason": "robot_restarted_stale"}` |

#### `capture_done.detail.reason` 전체 값

| 값 | 의미 |
|----|------|
| `null` | 정상 촬영 완료 |
| `"face_not_visible"` | 얼굴 키포인트 미확인(얼굴 없는 최고 신뢰도 사진 업로드) |
| `"person_not_visible"` | 유효 사진 0장 (또는 사람 위치 추정 불가로 촬영 생략) |
| `"some_angles_unsafe"` | 추가 각도 촬영 후보 중 일부가 장애물/벽으로 막힘 |
| `"time_limit"` | 촬영 전체 시간 상한(60초) 도달 |
| `"emergency_ended"` | 촬영 중 `end_emergency`로 종료 |
| `"person_not_found"` | 사람 미발견 상태에서 종료 (`total: 0`) |
| `"privacy_zone"` | 사진 금지 방(`no_photo_rooms`, 예: `bathroom`)에서 발견 (`total: 0`) |

### 3-4. Response (기대 규격)

- 성공: HTTP `200` 또는 `201` (예: `{"ok": true, "message_id": "evt-20261221-0001-01"}`)
- 같은 `message_id` + 동일 본문 재전송: HTTP `200` (중복 저장 안 함)
- 같은 `message_id` + 다른 본문: HTTP `409`
- 알 수 없는 `event_id` (시작 이벤트 미등록): HTTP `422`

---

## 4. `POST /api/robot/captures`

응급 중 촬영한 현장 사진(JPEG)과 메타데이터를 `multipart/form-data`로 업로드합니다.

### 4-1. 전송·재전송 정책

- **순서 게이트**: 해당 사고의 `emergency_started` 이벤트(`message_id`)가 서버에서 ACK될 때까지 업로드하지 않고 대기합니다.
- **응답 코드별 처리**:
  - `200`, `201`: 업로드 완료 → 큐에서 제거. (중복 `capture_id` 재전송 시 서버는 저장하지 않고 `200` 반환 기대)
  - `400`, `401`, `403`, `409`: 영구 실패 → 재시도 없이 폐기(drop).
  - `422`, `429`, `5xx`, 네트워크/타임아웃 오류: 초기 `30초`(`capture_retry_window_sec`) 동안 지수 백오프(`1s → 2s → 4s → 최대 8s`) 재시도 → 이후 SQLite 큐에 보관하여 `30초`(`capture_kept_retry_sec`)마다 또는 이벤트 서버 연결 복구 시 즉시 재시도합니다. 보관된 사진은 `next_try`로 뒤로 밀려 새 사진 업로드를 막지 않습니다.

### 4-2. Request (`multipart/form-data`)

| 파트 이름 | Content-Type | 파일명 | 내용 |
|-----------|--------------|--------|------|
| `meta` | `application/json` | 없음 | 아래 메타데이터 JSON 문자열 |
| `image` | `image/jpeg` | `<capture_id>.jpg` | 640×480 JPEG (품질 80) |

#### `meta` JSON 예시 및 필드

```json
{
  "event_id": "evt-20261221-0001",
  "capture_id": "550e8400-e29b-41d4-a716-446655440000",
  "robot_id": "tb3-01",
  "ts": "2026-12-21T16:41:18.420+09:00",
  "seq": 1,
  "total": null,
  "pose": { "x": -0.102, "y": 0.125, "yaw": 2.356 },
  "room": "living",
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
| `robot_id` | string | 로봇 식별자 |
| `ts` | string | 업로드 요청 생성 시각 (ISO 8601, ms, offset) |
| `seq` | integer | 사고 내 사진 순번 (1부터 증가) |
| `total` | null | 촬영 중에는 총 장수를 모르므로 항상 `null` (최종 장수는 `capture_done.detail.total`로 보고) |
| `pose` | object \| null | 촬영 시점 로봇 위치 `{ "x", "y", "yaw" }` |
| `room` | string \| null | 촬영 시점 로봇 방 |
| `detection.detected` | boolean | 사람 검출 여부 |
| `detection.confidence` | float \| null | 검출 신뢰도 |
| `detection.bbox` | `[x1, y1, x2, y2]` \| null | 640×480 이미지 기준 픽셀 바운딩 박스 |

---

## 5. 실시간 영상 스트리밍 (MediaMTX / WebRTC)

- **송출 경로**: 로봇 노트북 `ffmpeg` (H.264 `ultrafast`/`zerolatency`, 800kbps, TCP) → `rtsp://127.0.0.1:8554/<stream_id>`
- **관제 시청 주소**: `http://<로봇_노트북_IP>:8889/<stream_id>` (방화벽 `8889/tcp`, `8189/udp` 허용 필요)
- **`stream_id` 값**: 해당 사고의 `event_id`와 동일합니다.
- **시작 시점 및 사생활 보호 규칙**:
  - `emergency_started`에서는 **송출하지 않음** (`detail: null`).
  - 아래 조건을 처음 만족하는 이벤트의 `detail.stream_id`에 실려 서버로 전달됩니다.
    1. 경로 A(`simulation`, `mmwave`)의 `arrived`
    2. `person_found` (단, `evidence.surface == "furniture"`, 침대 등 `lying_allowed_zones`, `no_photo_rooms`인 경우 **송출 안 함**)
    3. `assessment_updated` (`severity == "emergency"` 격상 시 아직 미송출이면 시작)
    4. 응급 중 재시작 복구 `assessment_updated` (`detail.reason == "robot_restarted"`, 재시작 전 송출 중이었을 때)
- **종료 시점**: `end_emergency` 처리 시 즉시 중단.

---

## 6. 시나리오별 API 호출 흐름 요약

### ① 복약 배달
1. 로봇 `heartbeat`: `mode="idle"`, `docked=true`, `medication=null`
2. 서버 → `heartbeat` 응답: `command="medication_reminder"` (또는 `deliver_medication`), `command_id="cmd-010"`
3. 로봇 `heartbeat`: `command_result={"command_id":"cmd-010","status":"completed","error":null}`, `medication={"command_id":"cmd-010","state":"delivering"}`
4. 서버 → `heartbeat` 응답: `ack_command_id="cmd-010"`, `command="none"`
5. 사람 확인·음성 안내 후 로봇 `heartbeat`: `medication={"command_id":"cmd-010","state":"delivered"}` (미발견 시 `"person_not_seen"`)
6. 15초 대기 후 HOME 복귀 → 로봇 `heartbeat`: `docked=true`, `medication` 마지막 값 유지

### ② 활동 미감지 출동 (`check_resident`)
1. 서버 → `heartbeat` 응답: `command="check_resident"`
2. 로봇: `command_result(completed)` + `POST /api/robot/events` (`emergency_started`, `source="activity_alarm"`, `abnormal_type="unresponsive"`, `severity="suspected"`, `target=null`, `detail=null`)
3. 방 순회 탐색 (영상 미송출):
   - **바닥 발견**: `arrived` → `person_found(surface="floor", detail={"stream_id": ...})` → 영상 시작 + `POST /api/robot/captures` → 10초 정지 확인 시 `assessment_updated(severity="emergency")` → `capture_done`
   - **침대/가구 위 발견**: `person_found(surface="furniture", detail=null)` → 영상 없음, 사진 1장 → `capture_done`
   - **아무도 없음**: `person_not_found(detail={"checked_rooms": ["living", "bedroom"]})` → `end_emergency` 대기
4. 서버 → `heartbeat` 응답: `command="end_emergency"` → 로봇: 영상 종료 + `capture_done`(미완료 시) + `emergency_ended` → HOME 복귀

### ③ mmWave 좌표 출동 (`simulate_mmwave`)
1. 서버 → `heartbeat` 응답: `command="simulate_mmwave"`, `parameters={"x": -0.5, "y": 0.5}`
2. 로봇: `command_result(completed)` + `emergency_started(source="simulation", severity="suspected", target={"x": -0.5, "y": 0.5})`
3. 접근점 도착: `arrived(detail={"stream_id": ...})` → 영상 시작
4. 사람 발견 시: `person_found` → `POST /api/robot/captures` → (조건 충족 시 `assessment_updated(severity="emergency")`) → `capture_done`
5. `end_emergency` → `emergency_ended` → HOME 복귀

### ④ 응급 중 로봇 재시작 복구
1. 1시간 이내 재시작: 새 `boot_id`, 같은 `event_id`로 `heartbeat` 재개 + `assessment_updated(evidence=all unknown, detail={"reason":"robot_restarted", "stream_id": ...})` 전송 후 목표 재접근
2. 1시간 초과 재시작: `emergency_ended(detail={"reason":"robot_restarted_stale"})` 전송 후 대기/순찰 복귀
