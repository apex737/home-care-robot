// 명세 값(영문) → 화면 표시(한글)

export const EVENT_TYPE = {
  emergency_started: '응급 시작',
  arrived: '현장 도착',
  nav_failed: '이동 실패',
  person_found: '대상자 확인',
  person_not_found: '대상자 못 찾음',
  assessment_updated: '판단 변경',
  capture_done: '촬영 완료',
  emergency_ended: '로봇 응급 모드 종료',
}

export const SOURCE = {
  robot_camera: '경로 B · 순찰 중 발견',
  mmwave: '경로 A · mmWave',
  simulation: '경로 A · 시뮬레이션',
  activity_alarm: '활동 미감지 출동',
  watch: '워치',
  manual: '수동',
}

export const SEVERITY = { suspected: '의심', emergency: '응급', unknown: '미상' }

export const ABNORMAL = {
  fall_suspected: '낙상 의심',
  abnormal_posture: '이상 자세',
  unresponsive: '무반응',
  help_requested: '도움 요청',
  unknown: '미상',
}

export const STATUS = {
  unacknowledged: '미확인',
  acknowledged: '확인',
  responding: '대응 중',
  resolved: '해결',
}

export const CONNECTION = { online: '연결됨', delayed: '연결 확인 중', offline: '응답 없음' }

export const MODE = { patrol: '순찰', emergency: '응급', charging: '충전', idle: '대기', error: '오류' }

// 로봇 복약 배달 (heartbeat medication.state)
export const DELIVERY = {
  delivering: '배달 중',
  delivered: '안내 완료',
  person_not_seen: '사람 없음 → 복귀',
  aborted: '중단',
}

// capture_done.detail.reason
export const CAPTURE_REASON = {
  face_not_visible: '얼굴 안 보임',
  person_not_visible: '사진 0장',
  some_angles_unsafe: '일부 각도 막힘',
  time_limit: '60초 상한',
  emergency_ended: '촬영 중 응급 종료',
  person_not_found: '사람 못 찾음',
  privacy_zone: '사진 금지 구역',
}

// command_result.error
export const COMMAND_ERROR = {
  busy_emergency: '응급 중이라 거절',
  invalid_parameters: '잘못된 파라미터',
  target_out_of_map: '좌표가 지도 밖',
  nav2_unavailable: '주행 모듈 없음',
  not_in_emergency: '응급 중이 아님',
  event_mismatch: '사고 번호 불일치',
  not_docked: '로봇이 HOME 에 없음',
  no_med_spot: '할머니 자리 설정 없음',
  unsupported_command: '로봇이 모르는 명령',
  expired: '유효시간 지남',
  no_rooms_to_check: '둘러볼 방 설정 없음',
  internal_error: '로봇 내부 오류',
}

export const SURFACE = { floor: '바닥', furniture: '가구 위', unknown: '알 수 없음' }

export const NAV = { idle: '정지', moving: '이동 중', arrived: '도착', failed: '이동 실패' }

export const POSTURE = { standing: '서 있음', sitting: '앉아 있음', lying: '누워 있음', unknown: '알 수 없음' }

export const COMMAND = {
  end_emergency: '응급 해제',
  simulate_mmwave: 'mmWave 시뮬레이션',
  medication_reminder: '로봇 복약 배달',
  check_resident: '활동 미감지 출동',
}

export const MED_JOB_STATUS = { scheduled: '대기', preparing: '준비 중', prepared: '준비 완료', failed: '실패' }

// 약품 제어기 heartbeat state (12/22 명세)
export const MED_STATE = { idle: '대기', running: '작업 중', waiting_robot: '터틀봇 적재 대기', error: '오류 · 사람 확인 필요' }

// 약 1개마다 이 순서 (12/22 명세)
export const MED_STEPS = [
  { step: 'picking', name: 'SO-ARM', action: '약 집어 컨베이어에' },
  { step: 'conveying', name: '컨베이어', action: '끝단까지 이송' },
  { step: 'arrived', name: 'D435i', action: '도착·약 종류 확인' },
  { step: 'placing', name: 'Dobot', action: '터틀봇 바구니에' },
]

export const DEVICE_NAME = { soarm: 'SO-ARM', conveyor: '컨베이어', camera: 'D435i', dobot: 'Dobot' }

// job-events error.code → 뜻 · 약 위치 (12/22 명세 오류 코드표)
export const MED_ERROR = {
  invalid_job: '작업 형식 오류 · 약은 움직이지 않음',
  soarm_grasp_failed: 'SO-ARM 이 블록을 못 찾거나 못 잡음(3회) · 약은 제자리',
  soarm_error: 'SO-ARM 오류·시간 초과 · 약은 제자리 또는 SO-ARM 손',
  conveyor_error: '컨베이어 오류 또는 끝단에 다른 물건 · 약은 컨베이어 위',
  conveyor_timeout: '15초 안에 끝단 도착 안 보임 · 약은 컨베이어 위',
  arrival_not_detected: '끝단에 약이 안 보임 · 위치 확인 필요',
  wrong_medication: '카메라가 본 약이 다름 · 약은 컨베이어 끝단',
  robot_not_ready: '120초 안에 터틀봇이 HOME 에 없음 · 약은 끝단 또는 Dobot 흡착 상태',
  dobot_grasp_failed: 'Dobot 이 집은 뒤에도 끝단에 약이 보임 · 약은 컨베이어 끝단',
  dobot_error: 'Dobot 통신·알람·동작 오류 · 위치 확인 필요',
  aborted: '중단 요청으로 멈춤 · 마지막 단계가 끝난 곳',
  controller_stopped: '제어기 프로그램 종료 · 마지막 단계가 끝난 곳',
  not_started: '제어기가 15분 안에 시작하지 않음',
}

export const EVIDENCE_KEY = { posture: '자세', surface: '바닥', activity: '움직임', voice_response: '음성 응답' }

export const label = (map, key) => (key == null ? '-' : map[key] ?? key)

export function fmtTime(iso) {
  if (!iso) return '-'
  return new Date(iso).toLocaleTimeString('ko-KR', { hour12: false })
}

export function fmtDateTime(iso) {
  if (!iso) return '-'
  return new Date(iso).toLocaleString('ko-KR', { hour12: false })
}

// 방·탐색 지점 이름. 로봇은 "bedroom" 같은 방 이름 말고 "bedroom:bed" 같은 세부 지점도 보낸다 (12/22 명세)
export const ROOM_NAME = { living: '거실', bedroom: '침실', bathroom: '욕실', kitchen: '주방' }
const SPOT_NAME = { bed: '침대' }
export function placeName(s) {
  if (!s) return ''
  const [room, spot] = String(s).split(':')
  const r = ROOM_NAME[room] ?? room
  return spot ? `${r}(${SPOT_NAME[spot] ?? spot})` : r
}
