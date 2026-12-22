// 서버 REST 호출. 오류 응답({code, message})은 message 를 담은 Error 로 던진다.
async function request(method, url, body) {
  const res = await fetch(url, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
  })
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    throw new Error(data?.message || `요청 실패 (${res.status})`)
  }
  return data
}

export const api = {
  robots: () => request('GET', '/api/web/robots'),
  incidents: () => request('GET', '/api/web/incidents'),
  incident: (id) => request('GET', `/api/web/incidents/${id}`),
  changeStatus: (id, status) => request('PATCH', `/api/web/incidents/${id}/status`, { status }),
  command: (robotId, body) => request('POST', `/api/web/robots/${robotId}/commands`, body),
  activity: (hours) => request('GET', `/api/web/activity?hours=${hours}`),
  medication: () => request('GET', '/api/web/medication'),
  config: () => request('GET', '/api/web/config'),
  updateSchedule: (id, body) => request('PATCH', `/api/web/medication/schedules/${id}`, body),
  runMedicationNow: (scheduleId) => request('POST', '/api/web/medication/jobs', { schedule_id: scheduleId }),
  abortMedicationJob: (id) => request('POST', `/api/web/medication/jobs/${id}/abort`),
}
