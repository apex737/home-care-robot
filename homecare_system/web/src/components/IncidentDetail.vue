<script setup>
import { computed } from 'vue'
import { state, changeStatus, sendCommand } from '../store'
import {
  ABNORMAL, CAPTURE_REASON, EVENT_TYPE, EVIDENCE_KEY, SEVERITY, SOURCE, STATUS, SURFACE, fmtDateTime, fmtTime, label, placeName,
} from '../labels'

const d = computed(() => state.detail)
const inc = computed(() => d.value?.incident)
const isPathA = computed(() => ['mmwave', 'simulation'].includes(inc.value?.source))
// 영상은 바닥의 사람을 확인한 뒤에만 켜진다. 로봇 응급 모드가 끝나면 끊긴다.
const streamUrl = computed(() => {
  const base = state.config?.stream_base_url
  const id = inc.value?.stream_id
  return base && id && !inc.value.robot_ended_at ? `${base.replace(/\/+$/, "")}/${encodeURIComponent(id)}/` : null
})

/** 순번 1..최대 를 모두 그리고, 빠진 순번은 빈 칸으로 */
const rows = computed(() => {
  const tl = d.value?.timeline ?? []
  const max = tl.reduce((m, t) => Math.max(m, t.message_seq), 0)
  const bySeq = new Map(tl.map((t) => [t.message_seq, t]))
  return Array.from({ length: max }, (_, k) => ({ seq: k + 1, msg: bySeq.get(k + 1) }))
})

const STATUS_ACTIONS = [
  { status: 'acknowledged', text: '확인' },
  { status: 'responding', text: '대응 중' },
  { status: 'resolved', text: '해결' },
]

function summary(m) {
  const p = m.payload ?? {}
  const parts = []
  if (p.severity && m.type !== 'emergency_started') parts.push(`위험도 ${label(SEVERITY, p.severity)}`)
  if (p.abnormal_type && m.type !== 'emergency_started') parts.push(label(ABNORMAL, p.abnormal_type))
  if (p.evidence) {
    parts.push(Object.entries(p.evidence).map(([k, v]) => `${EVIDENCE_KEY[k] ?? k}: ${v}`).join(', '))
  }
  if (p.target) parts.push(`대상 좌표 (${p.target.x}, ${p.target.y})`)
  const d = p.detail ?? {}
  if (p.evidence?.surface && m.type === 'person_found') parts.unshift(label(SURFACE, p.evidence.surface))
  if (m.type === 'capture_done') parts.push(`사진 ${d.total ?? d.count ?? '?'}장${d.reason ? ` (${label(CAPTURE_REASON, d.reason)})` : ''}`)
  if (m.type === 'person_not_found') {
    if (d.checked_rooms) parts.push(`둘러본 곳: ${d.checked_rooms.map(placeName).join(', ')}`)
    if (d.reason === 'too_dark') parts.push('어두워서 확인 불가')
  }
  if (d.reason === 'robot_restarted') parts.push('로봇 재시작 후 이어 감')
  if (d.reason === 'robot_restarted_stale') parts.push('재시작 시 오래된 응급이라 로봇이 종료')
  if (d.stream_id) parts.push('영상 시작')
  if (p.room) parts.push(`로봇 위치 ${placeName(p.room)}`)
  return parts.join(' · ')
}

function release() {
  if (confirm(`${inc.value.event_id} 응급을 해제할까요? 로봇이 HOME 으로 돌아갑니다.`)) {
    sendCommand(inc.value.robot_id, { command: 'end_emergency', event_id: inc.value.event_id })
  }
}
</script>

<template>
  <section class="card detail">
    <p v-if="!inc" class="muted">왼쪽에서 사고를 선택하세요.</p>

    <template v-else>
      <header>
        <div>
          <h2>
            <span class="badge sev" :class="inc.severity">{{ label(SEVERITY, inc.severity) }}</span>
            {{ label(ABNORMAL, inc.abnormal_type) }}
          </h2>
          <div class="muted">{{ inc.event_id }} · {{ label(SOURCE, inc.source) }} · {{ inc.robot_id }}</div>
        </div>
        <span class="badge status big" :class="inc.status">{{ label(STATUS, inc.status) }}</span>
      </header>

      <dl class="grid">
        <div>
          <dt>위치</dt>
          <dd v-if="isPathA">대상 좌표 ({{ inc.target_x }}, {{ inc.target_y }})</dd>
          <dd v-else>{{ inc.room ? placeName(inc.room) : '-' }}</dd>
        </div>
        <div><dt>발생</dt><dd>{{ fmtDateTime(inc.started_at) }}</dd></div>
        <div>
          <dt>로봇 응급 모드</dt>
          <dd>{{ inc.robot_ended_at ? `종료 ${fmtTime(inc.robot_ended_at)}` : '진행 중' }}</dd>
        </div>
        <div v-if="inc.resolved_at"><dt>해결</dt><dd>{{ fmtDateTime(inc.resolved_at) }}</dd></div>
      </dl>

      <div v-if="!inc.robot_ended_at" class="video">
        <iframe v-if="streamUrl" :src="streamUrl" allow="autoplay; fullscreen" title="로봇 실시간 영상" />
        <div v-else class="video-empty">
          <template v-if="inc.stream_id">
            <strong>실시간 영상 자리 ({{ inc.stream_id }})</strong>
            <span>서버에 STREAM_BASE_URL(로봇 노트북 MediaMTX 주소)이 아직 설정되지 않아 영상을 띄우지 못했습니다</span>
          </template>
          <template v-else>
            <strong>영상 대기 중</strong>
            <span>로봇이 탐색 중입니다 — 바닥의 사람을 확인하면 여기에 실시간 영상이 켜집니다</span>
          </template>
        </div>
      </div>

      <div class="actions">
        <span class="muted small">담당자 처리</span>
        <button
          v-for="a in STATUS_ACTIONS"
          :key="a.status"
          class="status-btn"
          :class="[a.status, { current: inc.status === a.status }]"
          :disabled="inc.status === a.status"
          @click="changeStatus(inc.id, a.status)"
        >
          {{ inc.status === a.status ? '✓ ' : '' }}{{ a.text }}
        </button>
        <span class="spacer" />
        <button class="danger" :disabled="!!inc.robot_ended_at" @click="release">응급 해제</button>
      </div>
      <p class="muted small">
        응급 해제는 로봇을 HOME 으로 돌려보낼 뿐이고, 사고 해결은 담당자가 따로 표시합니다.
      </p>

      <h3>타임라인</h3>
      <ol class="timeline">
        <li v-for="row in rows" :key="row.seq" :class="{ gap: !row.msg }">
          <span class="seq">{{ String(row.seq).padStart(2, '0') }}</span>
          <template v-if="row.msg">
            <span class="time">{{ fmtTime(row.msg.robot_ts) }}</span>
            <strong>{{ label(EVENT_TYPE, row.msg.type) }}</strong>
            <span class="muted">{{ summary(row.msg) }}</span>
          </template>
          <span v-else class="muted">미수신</span>
        </li>
      </ol>

      <h3>사진 ({{ d.captures.length }})</h3>
      <p v-if="!d.captures.length" class="muted">아직 사진이 없습니다.</p>
      <div class="photos">
        <a v-for="c in d.captures" :key="c.id" :href="c.image_url" target="_blank" rel="noopener">
          <img :src="c.image_url" :alt="`사진 ${c.capture_seq}`" loading="lazy" />
          <span>#{{ c.capture_seq }} · {{ fmtTime(c.robot_ts) }}</span>
        </a>
      </div>
    </template>
  </section>
</template>
