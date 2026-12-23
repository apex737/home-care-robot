# 최종 스펙 (정량 지표) — 발표 장표용

> 기준일 2026-12-23. 모든 숫자는 실제로 잰 값이고, **[실물]** TurtleBot3 waffle_pi + RealSense D435i 아레나, **[시뮬]** Gazebo 로 구분한다.
> 출처는 표마다 적었다. 재지 않은 것은 "미측정"으로 둔다.

## 0. 시스템 구성 스펙

| 항목 | 값 |
|---|---|
| 로봇 | TurtleBot3 waffle_pi (Raspberry Pi 4 + OpenCR), 라이다 LDS, 카메라 RealSense D435i 컬러 640×480 (렌즈 높이 약 10.6cm, 화각 55.6°) |
| 연산 (노트북) | RTX 4050 Laptop 6GB, Ubuntu 22.04, ROS 2 Humble |
| 사람 인식 | YOLO26m-pose, 입력 960 (실물) / 640 (시뮬), 확정 기준 conf ≥ 0.55, 후보 0.30~0.55 |
| 보조 판단 | VLM Qwen3VL-4B (Q4_K_M, llama.cpp CUDA), **애매한 경우에만** 호출, 신고를 취소·지연하지 않음 |
| 자율주행 | SLAM 지도 + NAV2, 직사각 footprint 0.40×0.38m (회전 반경 0.306m) |
| 서버 연동 | HTTP JSON (heartbeat 1초, events, captures multipart), 영상 MediaMTX → WebRTC |
| 센서 연동 | **mmWave 센서 → 로봇 TCP 소켓** (포트 9100, 줄 단위 JSON + ack), 서버를 거치지 않고 경로 A 출동 |
| 단위 시험 | **241개 통과** (`tb3_core`, `tb3_nav`, 소켓 18개 포함) |

## 1. [핵심] 사람 인식: YOLO 단독 vs YOLO + VLM

### 1-1. [시뮬] 정답이 있는 장면 84장, 한 시점(사진 한 장) 단위 넘어짐 판정

넘어짐 69장 (바닥 누움 3자세 × 몸 방향 5 × 거리 3, 부분 가림 24) / 넘어지지 않음 15장 (서 있음 12, 빈 장면 3).
카메라는 로봇과 같은 640×480, 높이 0.107m. 완전 가림 4장은 한 장으로 판정 불가라 제외.

| 방법 | 넘어짐 검출률 | 오경보 | VLM 호출 비율 |
|---|---|---|---|
| YOLO 단독 | **70%** (48/69) | 0/15 | 0% |
| YOLO + VLM (첫 설계) | 81% (56/69) | 0/15 | 11% |
| **YOLO + VLM (최종 코드)** | **84%** (+14%p) | **0/15** | **13%** |
| 모든 장면에 VLM (상한, 참고) | 96% (66/69) | 0/15 | 100% |

| 몸 방향 (0° = 머리가 카메라 쪽, 180° = 발이 카메라 쪽) | YOLO 단독 | YOLO + VLM (첫 설계) | 모든 장면 VLM |
|---|---|---|---|
| 0° | 0% | 22% | 100% |
| 45° | 81% | 95% | 100% |
| 90° (옆모습) | 100% | 100% | 100% |
| 135° | 100% | 100% | 100% |
| 180° | 11% | 44% | 67% |

- 사람 존재 인식: YOLO 후보(≥0.30) 61/69 (88%), VLM `person=yes` 69/69 (100%), 빈 장면 VLM `no` 3/3
- 출처: `TEAM_SHARED/vlm_ambiguity_plan.md` 10·11절, 원자료 `step/data/vlm/compare/`

### 1-2. [실물] YOLO 가 못 본 장면을 VLM 이 찾음 (12/22)

| 장면 | YOLO 단독 | YOLO + VLM |
|---|---|---|
| 침대 위 누운 사람 (175mm 마네킹, 0.55~1m) | **0/4 회** 인식 (conf 0.00~0.16) → `person_not_found` | **2/2 회** 인식 (VLM 2.2초) → `person_found`(가구 위), 출동부터 발견 64~66초 |
| 가림막 뒤 누운 사람 (다리만 보임) | **0/9 장** (conf 0.15~0.30) | **9/9 장** `person=yes, lying` |
| 같은 사람, 넘겨다볼 자리로 이동 뒤 | 6/6 장 (conf 0.70~0.83, lying) | 6/6 장 |
| 바닥 누움 (거실, 12/21) | 확정까지 관찰 약 30초 (conf 0.40~0.51, 자리 2번 옮김) | **약 7초** (YOLO 후보 + VLM 일치 → 바로 신고) |

- 출처: `vlm_ambiguity_plan.md` 12·13절, `logs/real/1222_bed_vlm/`, `logs/real/1222_occluded_vlm/` (logs 는 git 제외)
- 한계: 실물은 장면 수가 적다 (마네킹 1개, 방 1곳). 빈 침대 오탐률은 미측정.

### 1-3. 인식 비용

| 항목 | 값 | 기준 |
|---|---|---|
| VLM 응답 시간 | [시뮬] 중앙값 1.21초 (최대 1.45) / [실물] 2.2초 | 3초 이하 |
| VLM 답 형식 위반 | 0/20 + 0/90 | 0회 |
| GPU 메모리 (YOLO + VLM 동시) | 4549 MiB (640) ~ 4.9GB (960) | 5.5GB 이하 |
| YOLO 추론 시간 | 43ms (640) / 107ms (960, 회전 3번 추론 최악) | — |
| VLM 이 돌 때 YOLO 지연 | 48ms → 154ms (로봇이 멈췄을 때만 호출하므로 순찰 영향 없음) | — |

## 2. 응급 대응 시간

| 항목 | 값 | 조건 |
|---|---|---|
| 데모 버튼(서버 경유 `simulate_mmwave`) → 서버가 `emergency_started` 받음 | 약 0.35초 (heartbeat 주기 1초에 따라 최대 약 1초) | [시뮬] |
| **mmWave 센서 TCP 소켓 → 서버가 `emergency_started` 받음** | **0.04~0.17초** (3회), 센서가 받는 ack 42~167ms | [시뮬] 12/23 |
| 활동 미감지 출동 → 사람 발견 | **61~66초** (4회) | [실물] HOME → 침실, 바닥 1·침대 2·선 사람 1 |
| 발견 → emergency 격상 | **10.4초** (규칙 10초 정지) | [실물] 바닥 누움 |
| 출동 → 발견 | 침대 약 70초 / 바닥 약 75초 | [시뮬] |
| 순찰 중 발견 → 신고 | VLM 끔 23.8초 → 켬 6.8~7.8초 (3회) | [시뮬] 애매한 누움 |
| 응급 흐름 전체 (시작 → 접근 → 사진 → 해제 → 복귀) | **10/10 성공**, 회당 21~87초 | [시뮬] 침실·거실 번갈아 |
| 현장 사진 | 발견 직후 1장, 최대 3장 | [실물·시뮬] |
| 실시간 영상 | 바닥 발견 시 송출 시작 (H.264, WebRTC), 침대 위 사람은 송출 안 함 | 정책 |

## 3. 통신 신뢰성

| 항목 | 값 | 조건 |
|---|---|---|
| heartbeat 주기 | 1초 | |
| 센서 소켓 | ping 왕복 중앙값 0.02ms (50회), 같은 `msg_id` 재전송 → `duplicate`·출동 1회, 형식 오류·토큰 불일치는 거절 | [시뮬] + 단위 시험 18개 |
| 서버 판정 | 10.0초 미수신 → "연결 확인 중", 30.2초 → "응답 없음", 복구 1초 안에 정상 | [시뮬] 30초 끊김 |
| 끊긴 동안 쌓인 이벤트·사진 | 복구 뒤 4~6초 안에 모두 도착, **유실 0, 중복 저장 0** | [시뮬] 로컬 큐 (SQLite) |
| 로봇 재시작 | boot_id 바뀜, 큐 재전송 이벤트 3개 + 사진 1장 모두 도착, 중복 0 | [시뮬] |
| 실서버 연동 | heartbeat 200 OK, 복약·활동 미감지·침대·응급(사진+영상) 4개 시나리오 통과 | [시뮬 → 실서버] 12/22 |

## 4. 이동·도킹·복약 배달

| 항목 | 값 | 조건 |
|---|---|---|
| 시작 위치 추정 | HOME 앞 라이다 스캔 맞춤, 벽 오차 평균 **5cm 넘으면 출발 안 함** | [실물] |
| 회전 안전 거리 | 목표점에서 반경 0.33m 안에 장애물 없게 자동 보정 (최대 0.30m 이동) | [시뮬] 벽 긁힘 0회 (수정 뒤) |
| HOME 도킹 정면 간격 | 약 **0.5cm** (목표 1cm) | [실물] ArUco + 정면 라이다 |
| HOME 도킹 각도 | 4~5° 비뚤어짐 (허용 범위로 판정) | [실물] |
| 복약 배달 정지 간격 (사람 앞) | **4.9cm** [실물] / 4.6cm [시뮬] | 서 있는 사람 |
| 복약 중 누운 사람 | 다가가지 않음 (밟기 0회) | [시뮬] 자세·라이다 일치 검사 |
| 배터리 감시 | 10.8V 아래면 경고 | [실물] |

## 5. 미측정 / 한계 (질문 대비)

- 실물 인식률을 장면 다양하게 잰 표본이 없다 (실물 1-2 는 사례). 빈 침대에서 VLM 오탐률 미측정.
- 시뮬 마네킹은 흰 단색, 배경이 단순해 VLM 에 유리하다.
- 와이파이 실제 끊김은 Mock 장애 주입으로만 흉내.
- 도킹 비뚤어짐 4~5° 남음.

## 6. API 명세 (최종본, 12/23)

> 전체 명세: `TEAM_SHARED/robot_api_spec.md` (필드·오류 코드·시나리오별 흐름). 여기는 장표용 요약.

### 6-1. 통신 경로

| # | 보내는 쪽 → 받는 쪽 | 주소 | 방식 | 시점 |
|---|---|---|---|---|
| 1 | 로봇 → 서버 (응답으로 명령) | `POST /api/robot/heartbeat` | HTTP JSON | 1초마다, 재전송 없음(최신 1건) |
| 2 | 로봇 → 서버 | `POST /api/robot/events` | HTTP JSON | 응급 단계마다, SQLite 큐 순서 보장·재전송 |
| 3 | 로봇 → 서버 | `POST /api/robot/captures` | multipart (meta JSON + JPEG 640×480) | 사람 확인 뒤, `emergency_started` ACK 다음 |
| 4 | 로봇 노트북 → 관제 | `http://<로봇IP>:8889/<event_id>` | WebRTC (H.264) | 바닥 발견·경로 A 도착·격상 때 시작, 해제 때 끝 |
| 5 | **mmWave 센서 → 로봇 노트북** | **`tcp://<로봇IP>:9100`** | **TCP 소켓, 줄 단위 JSON + ack** | **감지 즉시** (12/23 추가) |

공통: `Authorization: Bearer <token>` (HTTP 3개), ISO 8601 + 오프셋(ms), `map` 좌표계(m, rad), 시계 동기화 필수(명령 `expires_at` 검사).

### 6-2. 서버 → 로봇 명령 (heartbeat 응답)

| `command` | 파라미터 | 로봇 동작 |
|---|---|---|
| `check_resident` | 없음 | 활동 미감지 출동: `emergency_started(source=activity_alarm, unresponsive)` → 방 차례로 탐색 |
| `simulate_mmwave` | `{x, y}` | 데모 버튼 경로 A: `emergency_started(source=simulation, fall_suspected)` → 좌표 0.7m 앞 접근 |
| `medication_reminder` / `deliver_medication` | 선택 | `docked=true` 일 때만. 사람 앞 근접 정차 → 음성 안내 → 15초 → HOME. 진행은 `heartbeat.medication` |
| `end_emergency` | `event_id` 선택 | 영상 끝 → `emergency_ended` → HOME 복귀 |

결과는 다음 heartbeat 의 `command_result {command_id, status, error}`, 서버가 `ack_command_id` 로 확인할 때까지 반복. 같은 `command_id` 는 한 번만 실행, 만료면 `failed(expired)`.

### 6-3. 응급 이벤트 (`events.type`)

`emergency_started` → `arrived` / `nav_failed` → `person_found` / `person_not_found` → `assessment_updated`(격상 suspected → emergency) → `capture_done` → `emergency_ended`.
`message_id = {event_id}-{NN}` 로 중복 저장 방지. `source`: `robot_camera` / `mmwave` / `simulation` / `activity_alarm` (+ `watch`, `manual` 예약).

### 6-4. mmWave 소켓 메시지

```json
→ {"type":"fall","msg_id":"mmw01-000123","sensor_id":"mmw-01","x":-1.95,"y":0.05,"ts":"..."}
← {"type":"ack","msg_id":"mmw01-000123","status":"accepted","event_id":"evt-20261223-0003","error":null}
→ {"type":"ping"}    ← {"type":"pong"}
```

`status`: `accepted`(출동) / `rejected`(`busy_emergency`, `target_out_of_map`, `nav2_unavailable`, `invalid_message`, `unauthorized`, `line_too_long`, `internal_error`) / `duplicate`(같은 `msg_id`, 처음 결과 그대로) / `timeout`(3초 안에 처리 못 함 → 같은 `msg_id` 로 재전송).

### 6-5. 12/22 이후 바뀐 점

| 항목 | 내용 |
|---|---|
| mmWave TCP 소켓 | 새 입력 경로 (위 6-4). 서버 쪽 변경 없음, 결과는 기존 `events` 로 |
| VLM 으로만 확인한 사진 | `captures.meta.detection` = `{detected: true, confidence: null, bbox: null}` |
| `person_found` | 사람이 1m 안이거나 다가갈 자리가 없으면 그 자리에서 바로 확인 (좌표로 돌진하지 않음) |
| 복약 중 누운 사람 | 다가가지 않고 그 자리에서 안내 (밟음 방지), `medication.state` 값은 그대로 |
