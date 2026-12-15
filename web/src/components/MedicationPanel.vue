<script setup>
import { computed, reactive, watch } from 'vue'
import { state, saveSchedule, runMedicationNow } from '../store'
import {
  COMMAND_ERROR, CONNECTION, DELIVERY, DEVICE_NAME, MED_JOB_STATUS, MED_STATE, MED_STEPS, fmtTime, label,
} from '../labels'

const med = computed(() => state.medication)
const controller = computed(() => Object.values(med.value.devices)[0])
const latest = computed(() => med.value.jobs[0])
const recent = computed(() => med.value.jobs.slice(0, 5))
const busy = computed(() => med.value.jobs.some((j) => j.status === 'preparing'))

// 일정별 편집 중인 값 (서버 값이 바뀌면 다시 채움)
const drafts = reactive({})
watch(
  () => med.value.schedules,
  (list) => list.forEach((s) => { drafts[s.id] = { dose_time: s.dose_time, enabled: s.enabled } }),
  { immediate: true, deep: true },
)
const dirty = (s) => drafts[s.id] && (drafts[s.id].dose_time !== s.dose_time || drafts[s.id].enabled !== s.enabled)

/** 단계별 상태: done | active | failed | pending */
function stageState(job, step, index) {
  if (!job) return 'pending'
  const evs = job.events.filter((e) => e.step === step)
  if (evs.some((e) => e.status === 'failed')) return 'failed'
  if (evs.some((e) => e.status === 'succeeded')) return 'done'
  if (job.status !== 'preparing') return 'pending'
  if (evs.some((e) => e.status === 'started')) return 'active'
  // 시작 보고가 없는 단계(도착 확인): 앞 단계가 끝났으면 진행 중으로 본다
  const prev = MED_STEPS[index - 1]
  if (prev && job.events.some((e) => e.step === prev.step && e.status === 'succeeded')) return 'active'
  return 'pending'
}

const scheduleName = (job) => med.value.schedules.find((s) => s.id === job.schedule_id)?.medication_name ?? job.medication_id
const reminder = computed(() => med.value.lastReminder)
const robot = computed(() => Object.values(state.robots)[0])
const robotDocked = computed(() => robot.value?.docked === true && robot.value?.connection_state === 'online')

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
        <span class="muted small">어댑터 {{ controller.adapter }}</span>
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
            <tr><th>약</th><th>슬롯 → 분류함</th><th>시간</th><th>사용</th><th /></tr>
          </thead>
          <tbody>
            <tr v-for="s in med.schedules" :key="s.id">
              <td>{{ s.medication_name }}</td>
              <td class="muted small">{{ s.storage_slot }} → {{ s.destination }}</td>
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
            <span class="muted small">{{ latest.job_id }} · {{ scheduleName(latest) }} → {{ latest.destination }}</span>
            <span class="badge jstatus" :class="latest.status">{{ label(MED_JOB_STATUS, latest.status) }}</span>
          </template>
        </h3>
        <p v-if="!latest" class="muted">아직 작업이 없습니다.</p>
        <template v-else>
          <ol class="pipeline">
            <li v-for="(st, i) in MED_STEPS" :key="st.step" :class="stageState(latest, st.step, i)">
              <strong>{{ st.name }}</strong>
              <span>{{ st.action }}</span>
            </li>
            <li :class="deliveryStage">
              <strong>터틀봇</strong>
              <span>{{ deliveryText }}</span>
            </li>
          </ol>
          <p v-if="latest.status === 'failed'" class="danger small">
            실패: {{ latest.error }} — 자동으로 다시 실행하지 않습니다. 실제 적재 상태를 확인한 뒤 다시 실행하세요.
          </p>
          <p v-if="latest.status === 'scheduled' && !robotDocked" class="danger small">
            로봇이 HOME 에 없어 약을 실을 수 없습니다 — 로봇이 HOME 으로 돌아오면 시작합니다 (15분 지나면 not_started)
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
            <span v-if="j.error" class="danger small">{{ j.error }}</span>
          </li>
        </ul>
      </div>
    </div>
  </section>
</template>
