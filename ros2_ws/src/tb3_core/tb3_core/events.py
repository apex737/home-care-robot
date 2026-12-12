"""응급 이벤트: event_id 발급, 이벤트 JSON 만들기, 전송 스레드. ROS 와 무관한 순수 파이썬.

기준: ref/02 인터페이스 정의표 'POST /api/robot/events'

    ids = EventIdGen('~/.tb3/event_ids.json')
    inc = Incident(ids.new())                    # evt-20261212-0001
    body = inc.event('emergency_started', source='simulation', ..., robot_id=..., tz=...)
    sender.enqueue(body)                          # 기다리지 않음. 순서대로 보냄

event_id 는 로봇이 발급한다 (evt-YYYYMMDD-NNNN). 프로세스를 다시 켜도 같은 번호를 또 쓰면 서버가
'같은 ID 에 다른 내용'(409)으로 거절하므로, 날짜별 마지막 번호를 파일에 남겨 이어서 센다.
message_id = {event_id}-{nn}, 사고 안에서 01 부터. 같은 message_id 재전송은 서버가 중복 저장하지 않는다.

전송 규칙 (공통 규칙 표)
  - 200: ACK → 다음 이벤트
  - timeout·연결 실패·422·429·5xx: 일시 실패 → 즉시 3회 재시도 후 backoff(1→2→4…최대 10초)로 계속
  - 400·401·403·409: 재시도해도 같은 결과 → 기록하고 버림(운영자 확인)
  - 순서 보장: 앞 이벤트가 ACK 될 때까지 뒤 이벤트는 기다린다 (타임라인 순번)
  - Step 7 에서 SQLite 로컬 큐로 바꿔 프로세스 재시작에도 남게 한다 (지금은 메모리 큐)
"""
import json
import os
import queue
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

EVENT_TYPES = ('emergency_started', 'arrived', 'nav_failed', 'person_found', 'person_not_found',
               'assessment_updated', 'capture_done', 'emergency_ended')
SOURCES = ('robot_camera', 'mmwave', 'watch', 'manual', 'simulation')
SEVERITIES = ('suspected', 'emergency', 'unknown')
ABNORMAL_TYPES = ('fall_suspected', 'abnormal_posture', 'unresponsive', 'help_requested', 'unknown')

RETRY_CODES = {422, 429}            # + 5xx
DROP_CODES = {400, 401, 403, 409}


class EventIdGen:
    def __init__(self, state_path, tz='Asia/Seoul'):
        self.path = os.path.expanduser(state_path)
        self.tz = ZoneInfo(tz)

    def _load(self):
        try:
            with open(self.path, encoding='utf-8') as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def new(self):
        today = datetime.now(self.tz).strftime('%Y%m%d')
        st = self._load()
        n = st.get('n', 0) + 1 if st.get('date') == today else 1
        os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
        tmp = self.path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump({'date': today, 'n': n}, f)
        os.replace(tmp, self.path)          # 쓰다 꺼져도 파일이 깨지지 않게 (원자적 교체)
        return f'evt-{today}-{n:04d}'


class Incident:
    """사고 한 건. message_id 순번을 센다."""

    def __init__(self, event_id, source, robot_id, map_id, tz='Asia/Seoul'):
        self.event_id = event_id
        self.source = source
        self.robot_id = robot_id
        self.map_id = map_id
        self.tz = ZoneInfo(tz)
        self.nn = 0

    def event(self, type_, *, severity, abnormal_type, mode, pose, room, target=None, evidence=None,
              detail=None):
        if type_ not in EVENT_TYPES:
            raise ValueError(f'type={type_}')
        if severity not in SEVERITIES or abnormal_type not in ABNORMAL_TYPES:
            raise ValueError(f'severity={severity} abnormal_type={abnormal_type}')
        if type_ == 'emergency_started' and evidence is None and self.source not in ('mmwave', 'simulation'):
            raise ValueError('경로 B(robot_camera) emergency_started 는 evidence 필수')
        self.nn += 1
        return {
            'event_id': self.event_id,
            'message_id': f'{self.event_id}-{self.nn:02d}',
            'robot_id': self.robot_id,
            'ts': datetime.now(self.tz).isoformat(timespec='milliseconds'),
            'type': type_,
            'source': self.source,
            'severity': severity,
            'abnormal_type': abnormal_type,
            'mode': mode,
            'map_id': self.map_id,
            'pose': None if pose is None else
            {'x': round(pose[0], 3), 'y': round(pose[1], 3), 'yaw': round(pose[2], 3)},
            'room': room if pose is not None else None,
            'target': None if target is None else {'x': round(target[0], 3), 'y': round(target[1], 3)},
            'evidence': evidence,
            'detail': detail,
        }


class EventSender:
    def __init__(self, url, token, timeout_sec=2.0, logger=None, on_ack=None,
                 immediate_retries=3, backoff_max=10.0):
        self.url = url
        self.timeout_sec = timeout_sec
        self.log = logger or (lambda level, msg: None)
        self.on_ack = on_ack                  # on_ack(body) — 전송 스레드에서 불림. 가벼운 일만
        self.immediate_retries = immediate_retries
        self.backoff_max = backoff_max
        self._session = requests.Session()
        self._session.headers.update({'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'})
        self._q = queue.Queue()
        self._stop = threading.Event()
        self.acked = set()                    # ACK 받은 message_id
        self.stats = {'queued': 0, 'acked': 0, 'dropped': 0, 'attempts': 0, 'pending': 0}
        self._thread = threading.Thread(target=self._run, name='event-sender', daemon=True)
        self._thread.start()

    def enqueue(self, body):
        self.stats['queued'] += 1
        self.stats['pending'] += 1
        self._q.put(body)

    def is_acked(self, message_id):
        return message_id in self.acked

    def close(self):
        self._stop.set()

    def _post(self, body):
        """→ 'ok' / 'retry' / 'drop', 설명"""
        self.stats['attempts'] += 1
        try:
            r = self._session.post(self.url, json=body, timeout=self.timeout_sec)
        except requests.RequestException as e:
            return 'retry', type(e).__name__
        if r.status_code == 200:
            return 'ok', '200'
        if r.status_code in DROP_CODES:
            return 'drop', f'HTTP {r.status_code} {r.text[:120]}'
        if r.status_code in RETRY_CODES or r.status_code >= 500:
            return 'retry', f'HTTP {r.status_code}'
        return 'drop', f'HTTP {r.status_code}'

    def _run(self):
        while not self._stop.is_set():
            try:
                body = self._q.get(timeout=0.2)
            except queue.Empty:
                continue
            mid = body['message_id']
            tries, wait = 0, 1.0
            while not self._stop.is_set():
                res, why = self._post(body)
                tries += 1
                if res == 'ok':
                    self.acked.add(mid)
                    self.stats['acked'] += 1
                    self.log('info', f'이벤트 ACK {body["type"]} {mid}' + (f' ({tries}회째)' if tries > 1 else ''))
                    if self.on_ack:
                        try:
                            self.on_ack(body)
                        except Exception as e:  # noqa: BLE001
                            self.log('warn', f'on_ack 오류: {e}')
                    break
                if res == 'drop':
                    self.stats['dropped'] += 1
                    self.log('warn', f'이벤트 {mid} 거절, 재시도 안 함: {why}')
                    break
                if tries <= self.immediate_retries:
                    time.sleep(0.3)
                    continue
                self.log('warn', f'이벤트 {mid} 전송 실패({why}) → {wait:.0f}초 뒤 재시도')
                self._stop.wait(wait)
                wait = min(wait * 2, self.backoff_max)
            self.stats['pending'] -= 1
