<script setup>
import { computed, reactive, watch } from 'vue'
import { state, saveSchedule, runMedicationNow, abortMedicationJob } from '../store'
import {
  COMMAND_ERROR, CONNECTION, DELIVERY, DEVICE_NAME, MED_ERROR, MED_JOB_STATUS, MED_STATE, MED_STEPS, fmtTime, label,
} from '../labels'

const med = computed(() => state.medication)
const controller = computed(() => Object.values(med.value.devices)[0])
const latest = computed(() => med.value.jobs[0])
const recent = computed(() => med.value.jobs.slice(0, 5))
const busy = computed(() => med.value.jobs.some((j) => j.status === 'preparing'))
const running = (j) => j && (j.status === 'scheduled' || j.status === 'preparing')

// 일정별 편집 중인 값 (서버 값이 바뀌면 다시 채움)
const drafts = reactive({})
watch(
  () => med.value.schedules,
  (list) => list.forEach((s) => { drafts[s.id] = { dose_time: s.dose_time, enabled: s.enabled } }),
  { immediate: true, deep: true },
)
const dirty = (s) => drafts[s.id] && (drafts[s.id].dose_time !== s.dose_time || drafts[s.id].enabled !== s.enabled)

// 약이 여러 개면 단계가 약마다 반복된다 → 지금(마지막으로 보고된) 약 1개의 이벤트만 본다
const unitKey = (e) => `${e.detail?.item_index ?? 0}:${e.detail?.unit_index ?? 0}`
function currentUnitEvents(job) {
  const evs = job.events.filter((e) => e.step !== 'done')
  if (!evs.length) return []
  const key = unitKey(evs[evs.length - 1])
  return evs.filter((e) => unitKey(e) === key)
}
const totalUnits = (job) => job.quantity ?? 1
const unitProgress = computed(() => {
  const j = latest.value
  if (!j || !j.events.length || totalUnits(j) <= 1) return ''
  const last = j.events.filter((e) => e.step !== 'done').pop()
  return last ? `${(last.detail?.unit_index ?? 0) + 1} / ${totalUnits(j)}개째` : ''
})

/** 단계별 상태: done | active | waiting | failed | pending */
function stageState(job, step) {
  if (!job) return 'pending'
  if (job.status === 'prepared') return 'done'
  const evs = currentUnitEvents(job).filter((e) => e.step === step)
  if (evs.some((e) => e.status === 'failed' || e.status === 'aborted')) return 'failed'
  if (evs.some((e) => e.status === 'completed')) return 'done'
  if (job.status !== 'preparing') return 'pending'
  if (evs.some((e) => e.status === 'started')) {
    return step === 'placing' && controller.value?.state === 'waiting_robot' ? 'waiting' : 'active'
  }
  return 'pending'
}
function stageText(job, st) {
  const evs = job ? currentUnitEvents(job).filter((e) => e.step === st.step) : []
  const bad = evs.find((e) => e.status === 'failed' || e.status === 'aborted')
  if (bad) return bad.status === 'aborted' ? '중단' : '실패'
  if (stageState(job, st.step) === 'waiting') return '터틀봇 HOME 대기 (최대 120초)'
  const arrived = evs.find((e) => e.status === 'completed' && e.detail?.detected_medication_id)
  if (arrived) return `${arrived.detail.detected_medication_id} 확인${arrived.detail.confidence != null ? ` (${Math.round(arrived.detail.confidence * 100)}%)` : ''}`
  return st.action
}

const scheduleName = (job) => med.value.schedules.find((s) => s.id === job.schedule_id)?.medication_name ?? job.medication_id
const reminder = computed(() => med.value.lastReminder)
const robot = computed(() => Object.values(state.robots)[0])
const robotDocked = computed(() => robot.value?.docked === true && robot.value?.connection_state === 'online' && robot.value?.mode !== 'emergency')

// 마지막 칸(터틀봇 배달): 이 작업의 배달 상태(medication_delivery 알림, 또는 로봇 heartbeat 의 medication)
const delivery = computed(() => {
  const d = med.value.delivery
  return d && latest.value && d.job_id === latest.value.job_id ? d : null
})
const deliveryStage = computed(() => {
  if (!latest.value || latest.value.status !== 'prepared') return 'pending'
  if (reminder.value && reminder.value.status !== 'completed') return 'failed'
  if (!delivery.value) return 'active'
  return { delivering: 'active', delivered: 'done' }[delivery.value.state] ?? 'failed'
})
const deliveryText = computed(() => (delivery.value ? label(DELIVERY, delivery.value.state) : '약 배달'))
</script>

<template>
  <section class="card medication">
    <header>
      <h2>약품 준비</h2>
      <template v-if="controller">
        <span class="badge" :class="controller.connection_state">{{ label(CONNECTION, controller.connection_state) }}</span>
        <span class="badge mstate" :class="controller.state">{{ label(MED_STATE, controller.state) }}</span>
        <span class="modules">
          <span v-for="(s, k) in controller.devices" :key="k" class="module" :class="s">{{ DEVICE_NAME[k] ?? k }}</span>
        </span>
      </template>
      <span v-else class="muted small">제어기 연결 대기 중</span>
    </header>

    <div class="med-grid">
      <div>
        <h3>복약 일정 (한국 시간)</h3>
        <table class="schedules">
          <thead>
            <tr><th>약</th><th>슬롯</th><th>시간</th><th>사용</th><th /></tr>
          </thead>
          <tbody>
            <tr v-for="s in med.schedules" :key="s.id">
              <td>{{ s.medication_name }}</td>
              <td class="muted small">{{ s.storage_slot }}</td>
              <td><input v-if="drafts[s.id]" v-model="drafts[s.id].dose_time" type="time" /></td>
              <td><input v-if="drafts[s.id]" v-model="drafts[s.id].enabled" type="checkbox" /></td>
              <td class="row-actions">
                <button :disabled="!dirty(s)" @click="saveSchedule(s.id, drafts[s.id])">저장</button>
                <button :disabled="busy" :title="busy ? '진행 중인 작업이 끝난 뒤 실행할 수 있습니다' : ''" @click="runMedicationNow(s.id)">
                  지금 실행
                </button>
              </td>
            </tr>
          </tbody>
        </table>
        <p class="muted small">복약 시각 5분 전에 작업이 자동으로 만들어집니다. 시연은 "지금 실행"으로.</p>
      </div>

      <div>
        <h3>
          진행 상황
          <template v-if="latest">
            <span class="muted small">{{ latest.job_id }} · {{ scheduleName(latest) }} → 터틀봇 바구니</span>
            <span class="badge jstatus" :class="latest.status">{{ label(MED_JOB_STATUS, latest.status) }}</span>
            <span v-if="unitProgress" class="muted small">{{ unitProgress }}</span>
            <button
              v-if="running(latest)"
              class="abort"
              :disabled="latest.abort_requested"
              @click="abortMedicationJob(latest.id)"
            >
              {{ latest.abort_requested ? '중단 요청됨' : '중단' }}
            </button>
          </template>
        </h3>
        <p v-if="!latest" class="muted">아직 작업이 없습니다.</p>
        <template v-else>
          <ol class="pipeline">
            <li v-for="st in MED_STEPS" :key="st.step" :class="stageState(latest, st.step)">
              <strong>{{ st.name }}</strong>
              <span>{{ stageText(latest, st) }}</span>
            </li>
            <li :class="deliveryStage">
              <strong>터틀봇</strong>
              <span>{{ deliveryText }}</span>
            </li>
          </ol>
          <p v-if="latest.status === 'failed'" class="danger small">
            실패: {{ label(MED_ERROR, latest.error) }} ({{ latest.error }}) — 자동으로 다시 실행하지 않습니다.
            약 위치를 정리하고 제어기 터미널에서 리셋한 뒤 "지금 실행"으로 새 작업을 만드세요.
          </p>
          <p v-if="latest.status === 'scheduled' && !robotDocked" class="danger small">
            터틀봇이 HOME 에 없거나 응급 중이라 시작하지 않습니다 — 돌아오면 시작합니다 (15분 지나면 not_started)
          </p>
          <p v-else-if="latest.status === 'scheduled' && controller?.state === 'error'" class="danger small">
            제어기가 오류 상태라 새 작업을 받지 않습니다 — 제어기 터미널에서 리셋하세요
          </p>
          <p v-else-if="latest.status === 'scheduled'" class="muted small">제어기가 작업을 가져가기를 기다리는 중</p>
          <p v-if="reminder && reminder.status !== 'completed'" class="danger small">
            로봇이 배달을 거절: {{ label(COMMAND_ERROR, reminder.error) }} · {{ fmtTime(reminder.at) }}
          </p>
        </template>

        <h3>최근 작업</h3>
        <ul class="jobs">
          <li v-for="j in recent" :key="j.id">
            <span class="badge jstatus" :class="j.status">{{ label(MED_JOB_STATUS, j.status) }}</span>
            <span>{{ j.job_id }}</span>
            <span class="muted">{{ scheduleName(j) }}</span>
            <span class="muted small">{{ fmtTime(j.scheduled_at) }}</span>
            <span v-if="j.error" class="danger small" :title="label(MED_ERROR, j.error)">{{ j.error }}</span>
          </li>
        </ul>
      </div>
    </div>
  </section>
</template>
