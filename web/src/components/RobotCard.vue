<script setup>
import { computed, ref } from 'vue'
import { sendCommand } from '../store'
import { CONNECTION, MODE, NAV, POSTURE, fmtTime, label } from '../labels'

const props = defineProps({ robot: { type: Object, required: true } })

const x = ref(2.4)
const y = ref(1.05)
const r = computed(() => props.robot)
const inEmergency = computed(() => r.value.mode === 'emergency')
const modules = computed(() => Object.entries(r.value.modules ?? {}))
const person = computed(() => r.value.person)

function fmtNum(v, digits = 2) {
  return v == null ? '-' : Number(v).toFixed(digits)
}

function personText(p) {
  if (!p) return '-'
  if (p.detected === null) return `관찰 불가 (${p.observation_quality})`
  if (p.detected === false) return '사람 없음'
  return `${label(POSTURE, p.posture)} · ${p.activity === 'moving' ? '움직임' : '정지'} (${Math.round((p.confidence ?? 0) * 100)}%)`
}

function simulate() {
  sendCommand(r.value.robot_id, { command: 'simulate_mmwave', parameters: { x: Number(x.value), y: Number(y.value) } })
}
</script>

<template>
  <section class="card robot" :class="r.connection_state">
    <header>
      <h2>{{ r.robot_id }}</h2>
      <span class="badge" :class="r.connection_state">{{ label(CONNECTION, r.connection_state) }}</span>
      <span class="badge mode" :class="r.mode">{{ label(MODE, r.mode) }}</span>
      <span class="muted">마지막 수신 {{ fmtTime(r.received_at) }}</span>
    </header>

    <p v-if="r.connection_state !== 'online'" class="gap-note">
      ⚠ 감지 공백: {{ fmtTime(r.received_at) }} 이후 로봇 응답이 없습니다. 이 동안의 이상 상황은 감지되지 않습니다.
    </p>

    <dl class="grid">
      <div><dt>위치</dt><dd>{{ r.room ?? '-' }} ({{ fmtNum(r.pose_x) }}, {{ fmtNum(r.pose_y) }})</dd></div>
      <div><dt>이동</dt><dd>{{ label(NAV, r.nav_state) }}</dd></div>
      <div><dt>배터리</dt><dd>{{ r.battery == null ? '-' : Math.round(r.battery * 100) + '%' }}</dd></div>
      <div><dt>사람</dt><dd>{{ personText(person) }}</dd></div>
      <div v-if="r.event_id"><dt>진행 중 사고</dt><dd class="danger">{{ r.event_id }}</dd></div>
    </dl>

    <div class="modules">
      <span v-for="[name, s] in modules" :key="name" class="module" :class="s">{{ name }}</span>
    </div>

    <form class="sim" @submit.prevent="simulate">
      <span class="muted">경로 A 데모</span>
      <label>x <input v-model="x" type="number" step="0.05" /></label>
      <label>y <input v-model="y" type="number" step="0.05" /></label>
      <button type="submit" :disabled="inEmergency" :title="inEmergency ? '응급 중에는 로봇이 거절합니다' : ''">
        mmWave 시뮬레이션
      </button>
    </form>
  </section>
</template>
