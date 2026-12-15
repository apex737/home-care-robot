<script setup>
import { state, selectIncident } from '../store'
import { ABNORMAL, SEVERITY, SOURCE, STATUS, fmtTime, label } from '../labels'
</script>

<template>
  <section class="card list">
    <h2>사고 목록</h2>
    <p v-if="!state.incidents.length" class="muted">아직 사고가 없습니다.</p>
    <ul>
      <li
        v-for="i in state.incidents"
        :key="i.id"
        :class="[i.status, { selected: i.id === state.selectedId }]"
        @click="selectIncident(i.id)"
      >
        <div class="row">
          <span class="badge sev" :class="i.severity">{{ label(SEVERITY, i.severity) }}</span>
          <strong>{{ label(ABNORMAL, i.abnormal_type) }}</strong>
          <span class="badge status" :class="i.status">{{ label(STATUS, i.status) }}</span>
        </div>
        <div class="row muted">
          <span>{{ label(SOURCE, i.source) }}</span>
          <span>{{ fmtTime(i.started_at) }}</span>
        </div>
        <div class="row small muted">{{ i.event_id }}</div>
      </li>
    </ul>
  </section>
</template>
