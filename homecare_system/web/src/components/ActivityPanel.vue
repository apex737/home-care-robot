<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api } from '../api'
import { ROOM_NAME } from '../floorplan'
import { POSTURE, label } from '../labels'

const hours = ref(24)
const data = ref(null)
const error = ref(null)
let timer = null

async function load() {
  try {
    data.value = await api.activity(hours.value)
    error.value = null
  } catch (e) {
    error.value = e.message
  }
}

function setHours(h) {
  hours.value = h
  load()
}

onMounted(() => {
  load()
  timer = setInterval(load, 30_000)
})
onUnmounted(() => clearInterval(timer))

function withShare(items) {
  const max = Math.max(1, ...items.map((i) => i.count))
  const total = items.reduce((s, i) => s + i.count, 0) || 1
  return items.map((i) => ({ ...i, width: (i.count / max) * 100, pct: Math.round((i.count / total) * 100) }))
}

const rooms = computed(() => withShare(data.value?.rooms ?? []))
const postures = computed(() => withShare(data.value?.postures ?? []))
const validPct = computed(() => {
  const d = data.value
  return d && d.samples ? Math.round((d.valid_samples / d.samples) * 100) : 0
})
</script>

<template>
  <section class="card activity">
    <header>
      <h2>활동 관찰</h2>
      <div class="seg">
        <button :class="{ on: hours === 1 }" @click="setHours(1)">1시간</button>
        <button :class="{ on: hours === 24 }" @click="setHours(24)">24시간</button>
        <button :class="{ on: hours === 168 }" @click="setHours(168)">7일</button>
      </div>
    </header>

    <p v-if="error" class="danger small">{{ error }}</p>
    <p v-if="data" class="muted small">
      표본 {{ data.samples }}개 (유효 관찰 {{ validPct }}%) · 사람 발견 {{ data.found_samples }}회 ·
      순찰 중 5초마다 기록. 미발견은 외출의 증거가 아닙니다.
    </p>

    <div class="charts">
      <figure>
        <figcaption>방별 발견 횟수</figcaption>
        <p v-if="!rooms.length" class="muted small">기록 없음</p>
        <div v-for="r in rooms" :key="r.key" class="bar-row" :title="`${ROOM_NAME[r.key] ?? r.key}: ${r.count}회 (${r.pct}%)`">
          <span class="bar-label">{{ ROOM_NAME[r.key] ?? r.key }}</span>
          <span class="bar-track"><span class="bar" :style="{ width: r.width + '%' }" /></span>
          <span class="bar-value">{{ r.count }}</span>
        </div>
      </figure>

      <figure>
        <figcaption>자세 분포 (발견 시)</figcaption>
        <p v-if="!postures.length" class="muted small">기록 없음</p>
        <div v-for="p in postures" :key="p.key" class="bar-row" :title="`${label(POSTURE, p.key)}: ${p.count}회 (${p.pct}%)`">
          <span class="bar-label">{{ label(POSTURE, p.key) }}</span>
          <span class="bar-track"><span class="bar" :style="{ width: p.width + '%' }" /></span>
          <span class="bar-value">{{ p.pct }}%</span>
        </div>
      </figure>
    </div>
  </section>
</template>
