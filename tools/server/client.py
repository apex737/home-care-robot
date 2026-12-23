#!/usr/bin/env python3
"""관제 서버(homecare_system/server) API 클라이언트. 시뮬 시험 스크립트가 import 하고, 터미널에서도 쓴다. 표준 라이브러리만 사용.

    python3 tools/server/client.py status                      # 로봇 최신 상태 한 줄
    python3 tools/server/client.py events [N]                  # 최근 사고 N건(기본 1)의 이벤트·사진
    python3 tools/server/client.py watch                       # 서버 실시간 알림(SSE) 계속 보기
    python3 tools/server/client.py med | check | end           # 복약 배달 | 활동 미감지 출동 | 지금 응급 해제
    python3 tools/server/client.py mmwave X Y                  # 낙상 좌표
서버 주소: 환경변수 TB3_SERVER_URL (기본 http://127.0.0.1:8080), 로봇: TB3_ROBOT_ID (기본 tb3-01)
"""
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

DEFAULT_URL = 'http://127.0.0.1:8080'
LINK = {'online': 'ok', 'delayed': 'checking', 'offline': 'lost'}


def epoch(iso):
    """서버 시각(ISO 8601, Z) → epoch 초. 파이썬 3.10 은 Z 와 나노초를 못 읽어 잘라 낸다."""
    s = iso.replace('Z', '+00:00')
    head, dot, rest = s.partition('.')
    if dot:
        n = next((i for i, ch in enumerate(rest) if not ch.isdigit()), len(rest))
        s = f'{head}.{rest[:n][:6].ljust(6, "0")}{rest[n:]}'
    return datetime.fromisoformat(s).timestamp()


class ApiError(RuntimeError):
    """서버가 4xx·5xx 로 거절. (연결 실패는 OSError 그대로)"""


class Client:
    def __init__(self, url=None, robot_id=None):
        self.url = (url or os.environ.get('TB3_SERVER_URL') or DEFAULT_URL).rstrip('/')
        self.robot_id = robot_id or os.environ.get('TB3_ROBOT_ID') or 'tb3-01'
        self.t0 = time.time()
        self._base = None               # 이 값 이하의 사고 id 는 이전 실행의 기록 → events() 에서 뺀다
        self._closed = {}               # 끝난 지 오래된 사고 상세 (다시 안 읽음)
        self._bytes = {}                # 사진 id → 파일 크기
        self._results = {}              # command_id → SSE command_result
        self._sse_on = threading.Event()
        self._sse = None

    # ------------------------------------------------------------ HTTP
    def get(self, path):
        return self._call('GET', path)

    def _call(self, method, path, obj=None):
        req = urllib.request.Request(self.url + path, method=method,
                                     data=None if obj is None else json.dumps(obj).encode(),
                                     headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise ApiError(f'{method} {path} → {e.code} {e.read().decode(errors="replace")[:300]}') from None

    def alive(self):
        try:
            self.get('/api/web/config')
            return True
        except (OSError, ApiError, ValueError):
            return False

    # ------------------------------------------------------------ 로봇 상태
    def robot(self):
        """GET /api/web/robots 의 이 로봇 항목 (없으면 None)."""
        return next((r for r in self.get('/api/web/robots') if r['robot_id'] == self.robot_id), None)

    def heartbeat(self, fresh_only=True):
        """마지막 heartbeat 를 로봇이 보낸 모양(pose 묶음)으로. DB 에 남은 이전 실행의 상태는 None 으로 본다."""
        r = self.robot()
        if not r or (fresh_only and epoch(r['received_at']) < self.t0 - 3):
            return None
        pose = None if r.get('pose_x') is None else {'x': r['pose_x'], 'y': r['pose_y'], 'yaw': r['pose_yaw']}
        return dict(r, pose=pose, ts=epoch(r['robot_ts']), rx=epoch(r['received_at']))

    def link(self):
        """서버가 판정한 연결 상태: ok / checking(10초 미수신) / lost(30초 미수신)."""
        r = self.robot()
        return LINK[r['connection_state']] if r else 'none'

    # ------------------------------------------------------------ 사고
    def begin(self):
        """지금까지의 사고를 기준선으로 잡는다. 이후 events()·captures() 는 새 사고만 돌려준다."""
        self._base = max((i['id'] for i in self.get('/api/web/incidents')), default=0)

    def _details(self):
        if self._base is None:
            self.begin()
        out = []
        for i in reversed(self.get('/api/web/incidents')):           # 서버는 최신순 50건
            if i['id'] <= self._base or i['robot_id'] != self.robot_id:
                continue
            d = self._closed.get(i['id'])
            if d is None:
                d = self.get(f'/api/web/incidents/{i["id"]}')
                ended = i.get('robot_ended_at')
                if ended and time.time() - epoch(ended) > 120:       # 늦게 오는 이벤트·사진까지 받은 뒤 고정
                    self._closed[i['id']] = d
            out.append(d)
        # 최근 50건에서 밀려난 사고도 빠지지 않게 (긴 반복 시험)
        ids = {d['incident']['id'] for d in out}
        return [d for i, d in sorted(self._closed.items()) if i not in ids] + out

    def events(self):
        """새 사고의 이벤트 본문을 서버가 받은 순서로. _rx = 서버 수신 시각(epoch)."""
        rows = [(epoch(m['received_at']), d['incident']['id'], m['message_seq'], m['payload'])
                for d in self._details() for m in d['timeline']]
        return [dict(p, _rx=rx) for rx, _, _, p in sorted(rows, key=lambda r: r[:3])]

    def captures(self):
        """새 사고의 사진. bytes 는 서버가 저장한 파일을 실제로 내려받아 잰다."""
        out = []
        for d in self._details():
            started = next((epoch(m['received_at']) for m in d['timeline'] if m['type'] == 'emergency_started'), None)
            for c in d['captures']:
                if c['id'] not in self._bytes:
                    with urllib.request.urlopen(self.url + c['image_url'], timeout=5) as r:
                        self._bytes[c['id']] = len(r.read())
                meta = c['meta'] or {}
                out.append({'event_id': c['event_id'], 'capture_id': c['capture_id'], 'seq': c['capture_seq'],
                            'size': [c['width'], c['height']], 'bytes': self._bytes[c['id']],
                            'detection': meta.get('detection') or {}, 'room': meta.get('room'),
                            'since_started_sec': None if started is None else round(epoch(c['received_at']) - started, 1)})
        return out

    # ------------------------------------------------------------ 명령
    def current_event(self):
        """진행 중인 사고 번호: 로봇이 보고한 값, 없으면 로봇이 아직 끝내지 않은 가장 최근 사고."""
        r = self.robot()
        if r and r.get('event_id'):
            return r['event_id']
        return next((i['event_id'] for i in self.get('/api/web/incidents')
                     if i['robot_id'] == self.robot_id and not i.get('robot_ended_at')), None)

    def command(self, name, parameters=None, event_id=None, ttl=30):
        """명령 등록. 반환값에 posted_at(epoch) 을 더한다. 결과는 command_result() 로."""
        self._listen()
        t = time.time()
        body = {'command': name, 'ttl_seconds': int(ttl)}
        if parameters:
            body['parameters'] = parameters
        if event_id:
            body['event_id'] = event_id
        return dict(self._call('POST', f'/api/web/robots/{self.robot_id}/commands', body), posted_at=t)

    def end_emergency(self, event_id=None, ttl=30):
        eid = event_id or self.current_event()
        if not eid:
            raise ApiError('해제할 응급이 없습니다')
        return self.command('end_emergency', event_id=eid, ttl=ttl)

    def command_result(self, command_id):
        """로봇이 보고한 결과 {'state','error'} (아직이면 None). 서버는 결과를 SSE 로만 알려 준다."""
        r = self._results.get(command_id)
        return r and {'command_id': command_id, 'state': r['status'], 'error': r.get('error')}

    # ------------------------------------------------------------ SSE
    def stream(self):
        """실시간 알림을 (이름, 데이터) 로 하나씩. 연결이 끊기면 OSError 또는 정상 종료."""
        req = urllib.request.Request(self.url + '/api/web/stream', headers={'Accept': 'text/event-stream'})
        with urllib.request.urlopen(req, timeout=30) as r:           # 서버가 10초마다 ping 을 보냄
            name, data = None, []
            for raw in r:
                line = raw.decode('utf-8').rstrip('\r\n')
                if line.startswith('event:'):
                    name = line[6:].strip()
                elif line.startswith('data:'):
                    data.append(line[5:].strip())
                elif not line and name:
                    yield name, json.loads('\n'.join(data)) if data else None
                    name, data = None, []

    def _listen(self):
        if self._sse is None:
            self._sse = threading.Thread(target=self._sse_loop, daemon=True)
            self._sse.start()
        self._sse_on.wait(5)                     # 구독 전에 명령을 넣으면 결과 알림을 놓칠 수 있음

    def _sse_loop(self):
        while True:
            try:
                for name, data in self.stream():
                    self._sse_on.set()
                    if name == 'command_result':
                        self._results[data['command_id']] = data
            except (OSError, ValueError):
                pass
            self._sse_on.clear()
            time.sleep(0.5)


def main(argv):
    c = Client()
    cmd = argv[0] if argv else ''
    if cmd == 'status':
        h = c.heartbeat(fresh_only=False)
        if not h:
            print('로봇 heartbeat 를 아직 받은 적 없음')
            return 1
        print({k: h.get(k) for k in ('connection_state', 'mode', 'event_id', 'room', 'nav_state', 'pose', 'docked',
                                     'medication', 'battery')}, f'({time.time() - h["rx"]:.0f}초 전 수신)')
    elif cmd == 'events':
        for i in reversed(c.get('/api/web/incidents')[:int(argv[1]) if len(argv) > 1 else 1]):
            d = c.get(f'/api/web/incidents/{i["id"]}')
            print(f'== {i["event_id"]} {i["source"]} severity={i["severity"]} status={i["status"]}')
            for m in d['timeline']:
                p = m['payload']
                print(f'  {datetime.fromtimestamp(epoch(m["received_at"])):%H:%M:%S} {m["message_seq"]:02d} {m["type"]}'
                      f' severity={p.get("severity")} evidence={p.get("evidence")} detail={p.get("detail")}')
            for p in d['captures']:
                print(f'  사진 {p["capture_seq"]} {p["width"]}x{p["height"]} {c.url}{p["image_url"]}')
    elif cmd == 'watch':
        for name, data in c.stream():
            if name != 'ping':
                print(f'{datetime.now():%H:%M:%S} {name} {json.dumps(data, ensure_ascii=False)}', flush=True)
    elif cmd in ('med', 'check', 'end') or (cmd == 'mmwave' and len(argv) == 3):
        r = (c.command('medication_reminder') if cmd == 'med' else c.command('check_resident') if cmd == 'check'
             else c.end_emergency() if cmd == 'end'
             else c.command('simulate_mmwave', {'x': float(argv[1]), 'y': float(argv[2])}))
        print(f'명령 등록 {r["command_id"]} {r["command"]} {r.get("event_id") or ""}')
        end = time.monotonic() + 5
        while time.monotonic() < end and not c.command_result(r['command_id']):
            time.sleep(0.1)
        print('로봇 응답:', c.command_result(r['command_id']) or '5초 안에 없음')
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        pass
    except (OSError, ApiError) as ex:
        sys.exit(f'서버 요청 실패: {ex}')
