<script setup>
import { computed } from 'vue'
import { sendCommand } from '../store'
import { MMWAVE_TARGET, ROOM_NAME } from '../floorplan'
import { CONNECTION, DELIVERY, MODE, NAV, POSTURE, fmtTime, label } from '../labels'

const props = defineProps({ robot: { type: Object, required: true } })

const r = computed(() => props.robot)
const inEmergency = computed(() => r.value.mode === 'emergency')
const modules = computed(() => Object.entries(r.value.modules ?? {}))
const stuck = computed(() => r.value.mode === 'error' && r.value.modules?.navigation === 'error')

function fmtNum(v, digits = 2) {
  return v == null ? '-' : Number(v).toFixed(digits)
}

function personText(p) {
  if (r.value.docked) return 'HOME 대기 중 (관찰 안 함)'
  if (!p) return '-'
  if (p.detected === null) return `관찰 불가 (${p.observation_quality})`
  if (p.detected === false) return '사람 없음'
  return `${label(POSTURE, p.posture)} · ${p.activity === 'moving' ? '움직임' : '정지'} (${Math.round((p.confidence ?? 0) * 100)}%)`
}

function mmwave() {
  if (!MMWAVE_TARGET) return
  sendCommand(r.value.robot_id, { command: 'simulate_mmwave', parameters: { ...MMWAVE_TARGET } })
}

function checkResident() {
  sendCommand(r.value.robot_id, { command: 'check_resident' })
}
</script>

<template>
  <section class="card robot" :class="r.connection_state">
    <header>
      <h2>{{ r.robot_id }}</h2>
      <span class="badge" :class="r.connection_state">{{ label(CONNECTION, r.connection_state) }}</span>
      <span class="badge mode" :class="r.mode">{{ label(MODE, r.mode) }}</span>
      <span v-if="r.docked" class="badge docked">HOME 대기</span>
      <span class="muted">마지막 수신 {{ fmtTime(r.received_at) }}</span>
    </header>

    <p v-if="r.connection_state !== 'online'" class="gap-note">
      ⚠ 감지 공백: {{ fmtTime(r.received_at) }} 이후 로봇 응답이 없습니다. 이 동안의 이상 상황은 감지되지 않습니다.
    </p>
    <p v-if="stuck" class="gap-note">⚠ 로봇이 끼어 빠져나오기에 실패했습니다. 60초마다 스스로 다시 시도합니다.</p>

    <dl class="grid">
      <div><dt>위치</dt><dd>{{ ROOM_NAME[r.room] ?? r.room ?? '-' }} ({{ fmtNum(r.pose_x) }}, {{ fmtNum(r.pose_y) }})</dd></div>
      <div><dt>이동</dt><dd>{{ label(NAV, r.nav_state) }}</dd></div>
      <div><dt>배터리</dt><dd>{{ r.battery == null ? '-' : Math.round(r.battery * 100) + '%' }}</dd></div>
      <div><dt>사람</dt><dd>{{ personText(r.person) }}</dd></div>
      <div v-if="r.event_id"><dt>진행 중 사고</dt><dd class="danger">{{ r.event_id }}</dd></div>
      <div v-if="r.medication"><dt>복약 배달</dt><dd>{{ label(DELIVERY, r.medication.state) }} ({{ r.medication.command_id }})</dd></div>
    </dl>

    <div class="modules">
      <span v-for="[name, s] in modules" :key="name" class="module" :class="s">{{ name }}</span>
    </div>

    <div class="sim">
      <span class="muted">데모 출동</span>
      <button :disabled="inEmergency" :title="inEmergency ? '응급 중에는 로봇이 거절합니다' : ''" @click="checkResident">
        활동 미감지 출동
      </button>
      <button
        :disabled="inEmergency || !MMWAVE_TARGET"
        :title="!MMWAVE_TARGET ? '실물 지도의 인형 좌표가 아직 없습니다 (floorplan.js MMWAVE_TARGET)' : inEmergency ? '응급 중에는 로봇이 거절합니다' : ''"
        @click="mmwave"
      >
        mmWave 좌표 출동{{ MMWAVE_TARGET ? ` (${MMWAVE_TARGET.x}, ${MMWAVE_TARGET.y})` : ' (좌표 미설정)' }}
      </button>
    </div>
  </section>
</template>
