"""서버 API 2개 (heartbeat, job-events). 외부 패키지 없이 urllib만 쓴다.

- 모든 요청: JSON HTTP POST, Authorization: Bearer <토큰>
- job-events 전송 실패(연결 오류·타임아웃·5xx·429)는 backoff로 계속 재시도하고, 성공할 때까지 다음 물리 동작으로 넘어가지 않는다.
- 409(같은 event_seq에 다른 내용)는 재시도해도 소용없으므로 EventConflict로 알린다.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

log = logging.getLogger(__name__)


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


class EventConflict(RuntimeError):
    pass


class ApiError(RuntimeError):
    pass


class ApiClient:
    def __init__(self, url, token, timeout_s=3.0):
        self.url = url.rstrip("/")
        self.token = token
        self.timeout = timeout_s

    def _post(self, path, body):
        data = json.dumps(body, ensure_ascii=False).encode()
        req = urllib.request.Request(self.url + path, data=data, method="POST", headers={
            "Content-Type": "application/json", "Authorization": f"Bearer {self.token}"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                payload = json.loads(raw) if raw else {}
            except ValueError:
                payload = {"raw": raw[:200].decode(errors="replace")}
            return e.code, payload

    def heartbeat(self, body):
        """성공하면 응답 dict, 실패하면 ApiError (heartbeat는 2초 뒤 다시 보내므로 여기서 재시도 안 함)."""
        try:
            code, payload = self._post("/api/medication/heartbeat", body)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise ApiError(f"heartbeat 연결 실패: {e}") from e
        if code != 200:
            raise ApiError(f"heartbeat HTTP {code}: {payload}")
        return payload

    def post_event(self, event, stop_event: threading.Event | None = None):
        delay = 0.5
        while True:
            try:
                code, payload = self._post("/api/medication/job-events", event)
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                code, payload = None, str(e)
            if code == 200:
                return payload
            if code == 409:
                raise EventConflict(f"event_seq {event['event_seq']} 충돌(409): {payload}")
            if code is not None and 400 <= code < 500 and code not in (408, 429):
                raise ApiError(f"job-events HTTP {code}: {payload} (재시도 안 함)")
            log.warning("job-events 전송 실패 (%s) — %.1fs 뒤 재시도. 다음 동작은 보류", code or payload, delay)
            if stop_event is not None and stop_event.wait(delay):
                raise ApiError("종료 요청으로 이벤트 전송 중단")
            if stop_event is None:
                time.sleep(delay)
            delay = min(delay * 2, 5.0)


class EventReporter:
    """job 하나의 단계 보고. event_seq를 1부터 올린다."""

    def __init__(self, job_id, send, on_event=None):
        self.job_id = job_id
        self.send = send          # callable(event dict) — 성공할 때까지 블록
        self.seq = 0
        self.on_event = on_event

    def report(self, step, device, status, item_index=None, unit_index=None, detail=None, error=None):
        self.seq += 1
        event = {
            "job_id": self.job_id,
            "event_seq": self.seq,
            "item_index": item_index,
            "unit_index": unit_index,
            "step": step,
            "device": device,
            "status": status,
            "detail": detail or {},
            "error": error,
            "ts": now_iso(),
        }
        if self.on_event:
            self.on_event(event)
        self.send(event)
        return event
