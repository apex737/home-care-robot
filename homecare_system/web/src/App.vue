<script setup>
import { computed, onMounted } from 'vue'
import { state, connectSse, selectIncident } from './store'
import RobotCard from './components/RobotCard.vue'
import IncidentList from './components/IncidentList.vue'
import IncidentDetail from './components/IncidentDetail.vue'
import FloorMap from './components/FloorMap.vue'
import ActivityPanel from './components/ActivityPanel.vue'
import MedicationPanel from './components/MedicationPanel.vue'

const robots = computed(() => Object.values(state.robots))
const unacked = computed(() => state.incidents.filter((i) => i.status === 'unacknowledged'))
const SSE_TEXT = { connecting: '연결 중', open: '실시간 연결됨', reconnecting: '재연결 중…' }

onMounted(connectSse)
</script>

<template>
  <div class="app">
    <header class="top">
      <h1>홈케어 관제</h1>
      <span class="sse" :class="state.sse">● {{ SSE_TEXT[state.sse] }}</span>
    </header>

    <div v-if="state.sse === 'reconnecting'" class="stale">
      실시간 연결이 끊겼습니다. 다시 연결하는 중이며, 그동안 화면 정보는 최신이 아닐 수 있습니다.
    </div>

    <div v-if="unacked.length" class="alert" @click="selectIncident(unacked[0].id)">
      ⚠ 미확인 사고 {{ unacked.length }}건 — 가장 최근: {{ unacked[0].event_id }} (눌러서 보기)
    </div>

    <div class="robots">
      <div class="robot-col">
        <RobotCard v-for="r in robots" :key="r.robot_id" :robot="r" />
        <section v-if="!robots.length" class="card muted">로봇 연결 대기 중 (heartbeat 를 아직 받지 못했습니다)</section>
      </div>
      <FloorMap />
    </div>

    <main class="main">
      <IncidentList />
      <IncidentDetail />
    </main>

    <MedicationPanel />

    <ActivityPanel />

    <div class="toasts">
      <div v-for="t in state.toasts" :key="t.id" class="toast" :class="t.kind">{{ t.msg }}</div>
    </div>
  </div>
</template>
