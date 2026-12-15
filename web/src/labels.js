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

export const NAV = { idle: '정지', moving: '이동 중', arrived: '도착', failed: '이동 실패' }

export const POSTURE = { standing: '서 있음', sitting: '앉아 있음', lying: '누워 있음', unknown: '알 수 없음' }

export const COMMAND = {
  end_emergency: '응급 해제',
  simulate_mmwave: 'mmWave 시뮬레이션',
  medication_reminder: '로봇 복약 알림',
}

export const MED_JOB_STATUS = { scheduled: '대기', preparing: '준비 중', prepared: '준비 완료', failed: '실패' }

export const MED_STATE = { idle: '대기', busy: '작업 중', error: '오류', estop: '비상정지' }

export const MED_STEPS = [
  { step: 'picking', name: 'Dobot', action: '약 집기' },
  { step: 'conveying', name: '컨베이어', action: '이송' },
  { step: 'arrived', name: 'D435i', action: '도착 확인' },
  { step: 'placing', name: 'SO-ARM', action: '분류함 적재' },
]

export const DEVICE_NAME = { dobot: 'Dobot', conveyor: '컨베이어', so_arm: 'SO-ARM', camera: 'D435i' }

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
