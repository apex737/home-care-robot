"""사진 업로드 스레드 (Step 6). POST /api/robot/captures (multipart: meta JSON 문자열 + image JPEG).

규칙 (ref/02 장애 처리):
  - emergency_started 가 ACK 된 뒤에만 올린다 (사진이 이벤트보다 먼저 도착하지 않게). ACK 를 기다리는 동안 사진은 대기열에 남음
  - 422 = 서버가 event_id 를 아직 모름 → 약 30초 동안 backoff 재시도 후 로컬 보관
  - timeout·429·5xx → backoff 재시도 (최대 약 30초) 후 로컬 보관
  - 400·401·403·409 → 재시도 없이 로그
  - 로컬 보관: keep_dir/<capture_id>.jpg + .json (Step 7 재전송 큐가 다시 올림). 긴급 알림(이벤트)을 늦추지 않는다
"""
import json
import os
import queue
import threading
import time

import requests

DROP_CODES = {400, 401, 403, 409}


class CaptureUploader:
    def __init__(self, url, token, is_acked, timeout_sec=5.0, logger=None, retry_window_sec=30.0,
                 keep_dir='~/tb3_captures/pending'):
        self.url = url
        self.timeout_sec = timeout_sec
        self.is_acked = is_acked              # is_acked(message_id) → bool (EventSender.is_acked)
        self.log = logger or (lambda level, msg: None)
        self.retry_window_sec = retry_window_sec
        self.keep_dir = os.path.expanduser(keep_dir)
        self._session = requests.Session()
        self._session.headers.update({'Authorization': f'Bearer {token}'})
        self._q = queue.Queue()
        self._stop = threading.Event()
        self.stats = {'queued': 0, 'uploaded': 0, 'kept': 0, 'dropped': 0, 'attempts': 0}
        self.results = {}                     # capture_id → 'uploaded' / 'kept' / 'dropped'
        self._thread = threading.Thread(target=self._run, name='capture-uploader', daemon=True)
        self._thread.start()

    def enqueue(self, meta, jpeg, gate_message_id):
        """gate_message_id: 이 사진보다 먼저 ACK 돼야 하는 이벤트 (emergency_started 의 message_id)."""
        self.stats['queued'] += 1
        self._q.put((meta, jpeg, gate_message_id))

    def close(self):
        self._stop.set()

    def _post(self, meta, jpeg):
        self.stats['attempts'] += 1
        files = {'meta': (None, json.dumps(meta, ensure_ascii=False), 'application/json'),
                 'image': (f'{meta["capture_id"]}.jpg', jpeg, 'image/jpeg')}
        try:
            r = self._session.post(self.url, files=files, timeout=self.timeout_sec)
        except requests.RequestException as e:
            return 'retry', type(e).__name__
        if r.status_code in (200, 201):
            return 'ok', str(r.status_code)
        if r.status_code in DROP_CODES:
            return 'drop', f'HTTP {r.status_code} {r.text[:120]}'
        return 'retry', f'HTTP {r.status_code}'          # 422·429·5xx 등

    def _keep(self, meta, jpeg):
        os.makedirs(self.keep_dir, exist_ok=True)
        base = os.path.join(self.keep_dir, meta['capture_id'])
        with open(base + '.jpg', 'wb') as f:
            f.write(jpeg)
        with open(base + '.json', 'w') as f:
            json.dump(meta, f, ensure_ascii=False)
        return base

    def _run(self):
        while not self._stop.is_set():
            try:
                meta, jpeg, gate = self._q.get(timeout=0.2)
            except queue.Empty:
                continue
            cid = meta['capture_id']
            while not self._stop.is_set() and gate and not self.is_acked(gate):
                self._stop.wait(0.2)                          # emergency_started ACK 기다림
            t0, wait, tries = time.monotonic(), 1.0, 0
            while not self._stop.is_set():
                res, why = self._post(meta, jpeg)
                tries += 1
                if res == 'ok':
                    self.stats['uploaded'] += 1
                    self.results[cid] = 'uploaded'
                    self.log('info', f'사진 업로드 seq={meta["seq"]} {cid[:8]} ({len(jpeg) // 1024}KB)'
                             + (f' {tries}회째' if tries > 1 else ''))
                    break
                if res == 'drop':
                    self.stats['dropped'] += 1
                    self.results[cid] = 'dropped'
                    self.log('warn', f'사진 {cid[:8]} 거절, 재시도 안 함: {why}')
                    break
                if time.monotonic() - t0 >= self.retry_window_sec:
                    path = self._keep(meta, jpeg)
                    self.stats['kept'] += 1
                    self.results[cid] = 'kept'
                    self.log('warn', f'사진 {cid[:8]} 업로드 실패({why}) → 로컬 보관 {path}.jpg')
                    break
                self.log('warn', f'사진 {cid[:8]} 업로드 실패({why}) → {wait:.0f}초 뒤 재시도')
                self._stop.wait(wait)
                wait = min(wait * 2, 8.0)
