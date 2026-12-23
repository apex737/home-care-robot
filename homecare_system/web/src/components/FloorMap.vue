<script setup>
import { computed } from 'vue'
import { state } from '../store'
import { FLOORPLAN, MAP_IMAGE } from '../floorplan'

const S = 100 // 1m = 100 SVG 단위
const PAD = 0.25

const bounds = computed(() => {
  const xs = FLOORPLAN.rooms.flatMap((r) => [r.x, r.x + r.w])
  const ys = FLOORPLAN.rooms.flatMap((r) => [r.y, r.y + r.h])
  return { minX: Math.min(...xs) - PAD, maxX: Math.max(...xs) + PAD, minY: Math.min(...ys) - PAD, maxY: Math.max(...ys) + PAD }
})
// 실제 지도(SLAM) 그림: 왼쪽 아래가 origin, 한 칸 = resolution m
const mapImg = computed(() => {
  const M = MAP_IMAGE
  if (!M) return null
  const w = M.width * M.resolution
  const h = M.height * M.resolution
  return { x: px(M.origin.x), y: py(M.origin.y + h), w: w * S, h: h * S }
})
const viewBox = computed(() => {
  const b = bounds.value
  return `0 0 ${(b.maxX - b.minX) * S} ${(b.maxY - b.minY) * S}`
})
// map 좌표(y 위쪽) → SVG 좌표(y 아래쪽)
const px = (x) => (x - bounds.value.minX) * S
const py = (y) => (bounds.value.maxY - y) * S

const robot = computed(() => Object.values(state.robots)[0])
const robotPos = computed(() => {
  const r = robot.value
  if (!r || r.pose_x == null || r.pose_y == null) return null
  const yaw = r.pose_yaw ?? 0
  return {
    x: px(r.pose_x), y: py(r.pose_y),
    hx: px(r.pose_x + 0.35 * Math.cos(yaw)), hy: py(r.pose_y + 0.35 * Math.sin(yaw)),
  }
})

// 선택한 사고가 아직 해결 전이면 위치 표시: 경로 A 는 대상 좌표, 경로 B 는 방
const inc = computed(() => state.detail?.incident)
const target = computed(() => {
  const i = inc.value
  if (!i || i.status === 'resolved' || i.target_x == null) return null
  return { x: px(i.target_x), y: py(i.target_y) }
})
const incidentRoom = computed(() => (inc.value && inc.value.status !== 'resolved' && inc.value.target_x == null ? inc.value.room : null))
</script>

<template>
  <section class="card floormap">
    <header>
      <h2>평면도</h2>
      <span class="muted small">map {{ FLOORPLAN.mapId }} · 실물 지도 12/22</span>
    </header>
    <svg :viewBox="viewBox" role="img" aria-label="평면도: 로봇 위치와 사고 위치">
      <image
        v-if="mapImg" class="slam" :href="MAP_IMAGE.src"
        :x="mapImg.x" :y="mapImg.y" :width="mapImg.w" :height="mapImg.h" preserveAspectRatio="none"
      />
      <g v-for="room in FLOORPLAN.rooms" :key="room.id">
        <rect
          class="room"
          :class="{ current: robot?.room === room.id, incident: incidentRoom === room.id }"
          :x="px(room.x)" :y="py(room.y + room.h)" :width="room.w * S" :height="room.h * S"
        />
        <text class="room-name" :x="px(room.x) + 8" :y="py(room.y + room.h) + 20">{{ room.name }}</text>
      </g>
      <rect
        v-for="z in FLOORPLAN.restZones" :key="z.name" class="rest"
        :x="px(z.x)" :y="py(z.y + z.h)" :width="z.w * S" :height="z.h * S"
      />

      <g v-for="p in FLOORPLAN.spots" :key="p.id" class="spot">
        <rect :x="px(p.x) - 7" :y="py(p.y) - 7" width="14" height="14" />
        <text :x="px(p.x) + 11" :y="py(p.y) + 6">{{ p.name }}</text>
      </g>

      <g v-if="target" class="target">
        <circle :cx="target.x" :cy="target.y" r="18" />
        <line :x1="target.x - 10" :y1="target.y - 10" :x2="target.x + 10" :y2="target.y + 10" />
        <line :x1="target.x - 10" :y1="target.y + 10" :x2="target.x + 10" :y2="target.y - 10" />
      </g>

      <g v-if="robotPos" class="robot-dot" :class="[robot.connection_state, robot.mode]">
        <line :x1="robotPos.x" :y1="robotPos.y" :x2="robotPos.hx" :y2="robotPos.hy" />
        <circle :cx="robotPos.x" :cy="robotPos.y" r="12" />
        <title>{{ robot.robot_id }} ({{ robot.pose_x?.toFixed(2) }}, {{ robot.pose_y?.toFixed(2) }})</title>
      </g>
    </svg>
    <div class="map-legend small muted">
      <span><i class="dot robot" /> 로봇(선: 바라보는 방향)</span>
      <span><i class="dot target" /> 사고 대상 좌표(경로 A)</span>
      <span><i class="sq incident" /> 사고 발생 방(경로 B)</span>
      <span v-if="FLOORPLAN.restZones.length"><i class="sq rest" /> 누워도 되는 구역</span>
      <span><i class="sq spot" /> {{ FLOORPLAN.spots.map((p) => p.name).join(' · ') }}</span>
    </div>
  </section>
</template>
