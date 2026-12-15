import { reactive } from 'vue'
import { api } from './api'
import { COMMAND, CONNECTION, label } from './labels'

/** 화면 전체가 쓰는 상태 하나. 컴포넌트는 이걸 읽고, 바꾸는 건 아래 함수로만 한다. */
export const state = reactive({
  sse: 'connecting', // connecting | open | reconnecting
  robots: {}, // robot_id → RobotStatusView
  incidents: [], // 최신순
  selectedId: null,
  detail: null, // { incident, timeline, captures }
  toasts: [],
  medication: { devices: {}, schedules: [], jobs: [], lastReminder: null },
})

// ------------------------------------------------------------------ 조회
export async function loadSnapshot() {
  try {
    const [robots, incidents] = await Promise.all([api.robots(), api.incidents()])
    state.robots = Object.fromEntries(robots.map((r) => [r.robot_id, r]))
    state.incidents = incidents
    if (state.selectedId) await selectIncident(state.selectedId)
  } catch (e) {
    toast(`상태를 불러오지 못했습니다: ${e.message}`, 'error')
  }
  await loadMedication()
}

export async function loadMedication() {
  try {
    const m = await api.medication()
    state.medication.devices = Object.fromEntries(m.devices.map((d) => [d.device_id, d]))
    state.medication.schedules = m.schedules
    state.medication.jobs = m.jobs
  } catch (e) {
    toast(`약품 상태를 불러오지 못했습니다: ${e.message}`, 'error')
  }
}

export async function saveSchedule(id, body) {
  try {
    const s = await api.updateSchedule(id, body)
    const i = state.medication.schedules.findIndex((x) => x.id === id)
    if (i >= 0) state.medication.schedules[i] = s
    toast(`복약 일정 저장: ${s.medication_name} ${s.dose_time}${s.enabled ? '' : ' (중지)'}`, 'ok')
  } catch (e) {
    toast(e.message, 'error')
  }
}

export async function runMedicationNow(scheduleId) {
  try {
    const j = await api.runMedicationNow(scheduleId)
    toast(`약품 작업 생성 ${j.job_id} — 제어기 대기`)
  } catch (e) {
    toast(e.message, 'error')
  }
}

export async function selectIncident(id) {
  state.selectedId = id
  try {
    state.detail = await api.incident(id)
  } catch (e) {
    toast(e.message, 'error')
  }
}

// ------------------------------------------------------------------ 조작
export async function changeStatus(id, status) {
  try {
    upsertIncident(await api.changeStatus(id, status))
  } catch (e) {
    toast(e.message, 'error')
  }
}

export async function sendCommand(robotId, body) {
  try {
    const c = await api.command(robotId, body)
    toast(`${label(COMMAND, c.command)} 명령 전송 (${c.command_id}) — 로봇 응답 대기`)
  } catch (e) {
    toast(e.message, 'error')
  }
}

export function toast(msg, kind = 'info') {
  const id = Date.now() + Math.random()
  state.toasts.push({ id, msg, kind })
  setTimeout(() => {
    const i = state.toasts.findIndex((t) => t.id === id)
    if (i >= 0) state.toasts.splice(i, 1)
  }, 6000)
}

// ------------------------------------------------------------------ 실시간(SSE)
function upsertIncident(view) {
  const i = state.incidents.findIndex((x) => x.id === view.id)
  if (i >= 0) state.incidents[i] = view
  else state.incidents.unshift(view)
  if (state.detail?.incident.id === view.id) state.detail.incident = view
}

// 서버는 10초마다 ping 을 보낸다. 25초 동안 아무 이벤트도 없으면 연결이 죽은 것으로 본다.
// (서버가 꺼지면 Vite 프록시가 연결을 끊지 않고 열어 둘 수 있어서 onerror 만으로는 알 수 없다)
const STALE_MS = 25_000
const RETRY_MS = 3_000
let es = null
let lastSeen = 0
let retryTimer = null

export function connectSse() {
  openSse()
  setInterval(() => {
    if (state.sse === 'open' && Date.now() - lastSeen > STALE_MS) {
      console.warn('SSE 응답 없음 — 다시 연결')
      reconnectLater()
    }
  }, 5_000)
}

function reconnectLater() {
  state.sse = 'reconnecting'
  es?.close()
  clearTimeout(retryTimer)
  retryTimer = setTimeout(openSse, RETRY_MS)
}

function openSse() {
  es?.close()
  es = new EventSource('/api/web/stream')
  lastSeen = Date.now()
  const on = (name, fn) =>
    es.addEventListener(name, (e) => {
      lastSeen = Date.now()
      fn(JSON.parse(e.data))
    })

  // 처음 연결과 재연결 모두 'connected' 가 온다 → 끊긴 동안 놓친 것을 전체 조회로 메운다
  on('connected', () => {
    state.sse = 'open'
    loadSnapshot()
  })
  on('ping', () => {})
  es.onerror = () => {
    // 서버가 아예 없을 때(프록시 502 등) 브라우저는 재시도를 포기하므로 직접 다시 연결한다
    reconnectLater()
  }

  on('incident_created', (v) => {
    upsertIncident(v)
    beep()
    toast(`새 사고: ${v.event_id}`, 'alert')
    if (!state.selectedId || state.detail?.incident.status === 'resolved') selectIncident(v.id)
  })
  on('incident_updated', upsertIncident)

  on('event_added', (m) => {
    const d = state.detail
    if (d?.incident.id !== m.incident_id || d.timeline.some((t) => t.message_id === m.message_id)) return
    d.timeline.push(m)
    d.timeline.sort((a, b) => a.message_seq - b.message_seq) // 늦게 온 이벤트는 제자리로
  })

  on('capture_added', (c) => {
    const d = state.detail
    if (d?.incident.id !== c.incident_id || d.captures.some((x) => x.id === c.id)) return
    d.captures.push(c)
    d.captures.sort((a, b) => (a.capture_seq ?? 0) - (b.capture_seq ?? 0))
  })

  on('robot_status', (r) => {
    state.robots[r.robot_id] = r
  })
  on('robot_connection', (c) => {
    const r = state.robots[c.robot_id]
    if (r) r.connection_state = c.state
    else loadSnapshot()
    toast(`${c.robot_id} ${label(CONNECTION, c.state)}`, c.state === 'online' ? 'ok' : 'warn')
  })

  on('medication_status', (d) => {
    state.medication.devices[d.device_id] = d
  })
  on('medication_job', (j) => {
    const jobs = state.medication.jobs
    const i = jobs.findIndex((x) => x.id === j.id)
    if (i >= 0) jobs[i] = j
    else jobs.unshift(j)
    if (jobs.length > 20) jobs.length = 20
  })

  on('command_result', (r) => {
    if (r.command === 'medication_reminder') state.medication.lastReminder = { ...r, at: new Date().toISOString() }
    const ok = r.status === 'completed'
    toast(`${label(COMMAND, r.command)} ${ok ? '완료' : '실패'}${r.error ? ` (${r.error})` : ''}`, ok ? 'ok' : 'error')
  })
}

// ------------------------------------------------------------------ 소리 알림
// 브라우저 정책상 사용자가 한 번 클릭한 뒤에만 소리를 낼 수 있다.
let audio = null
if (typeof window !== 'undefined') {
  window.addEventListener('pointerdown', () => {
    audio ??= new (window.AudioContext || window.webkitAudioContext)()
  }, { once: true })
}

function beep() {
  if (!audio) return
  try {
    for (let i = 0; i < 3; i++) {
      const t = audio.currentTime + i * 0.25
      const osc = audio.createOscillator()
      const gain = audio.createGain()
      osc.frequency.value = 880
      gain.gain.setValueAtTime(0.2, t)
      gain.gain.exponentialRampToValueAtTime(0.001, t + 0.2)
      osc.connect(gain).connect(audio.destination)
      osc.start(t)
      osc.stop(t + 0.2)
    }
  } catch {
    /* 소리는 부가 기능 */
  }
}
