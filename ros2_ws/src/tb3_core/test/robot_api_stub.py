"""로봇 통신 단위 시험용 서버 대역 (표준 라이브러리만). 시험 안에서만 띄운다. 실제 관제 서버는 homecare_system/server.

로봇 API 3개(heartbeat·events·captures)를 받아 필드를 검사하고 메모리에 적는다. DB·자바 없이 장애(끊김·ACK 유실·재시작)를
빠르게 재현하려고 남겨 두었다. 실제 서버와 맞는지는 tools/server/contract_test.py 가 확인한다.
  add_command()  명령 등록 → 다음 heartbeat 응답에 실음
  set_fault()    refuse(응답 없이 끊음) | 503 | timeout(6초) | ack_lost(처리하고 응답만 버림) | none
  status()       수신 통계, S 에 받은 기록. ARGS.state_file 을 주면 기록을 파일로 이어 감 (서버 재시작 시험)
"""
import json
import os
import re
import struct
from email.parser import BytesParser
from email.policy import HTTP
import threading
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

KST = ZoneInfo('Asia/Seoul')
HB_FIELDS = ['robot_id', 'boot_id', 'seq', 'ts', 'mode', 'event_id', 'map_id', 'pose', 'room',
             'nav_state', 'battery', 'person', 'modules', 'command_result']
MODES = {'patrol', 'emergency', 'charging', 'idle', 'error'}
NAV_STATES = {'idle', 'moving', 'arrived', 'failed'}
MED_STATES = {'delivering', 'delivered', 'person_not_seen', 'aborted'}


def now():
    return datetime.now(KST)


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.boots = {}          # boot_id → {first_seq, last_seq, count, gaps, out_of_order, ...}
        self.last_rx = None      # 마지막 heartbeat 수신 monotonic
        self.intervals = []      # 연속 수신 간격(초), 같은 boot_id 안에서
        self.link = 'none'       # none / ok / checking(10s) / lost(30s)
        self.commands = []       # 대기 명령 [{command_id, command, event_id, expires_at, parameters, state}]
        self.cmd_seq = 0
        self.last_hb = None
        self.last_docked = None
        self.last_med = None     # 마지막 (command_id, state) 조합 — 바뀔 때만 로그 출력 (interface G절)
        self.events = 0
        self.captures = 0
        self.event_log = []      # 받은 이벤트 (중복 제외)
        self.by_mid = {}         # message_id → body (409 판정)
        self.current_event = None
        self.capture_log = []    # 받은 사진 meta (+ 검사 결과)
        self.started_at = {}     # event_id → emergency_started 수신 monotonic
        self.duplicates = {'events': 0, 'captures': 0}   # 같은 message_id·capture_id 재수신 (저장 안 함)
        self.fault = {'mode': 'none', 'until': 0.0, 'paths': None}


S = State()
ARGS = None


def save_state():
    """S.lock 을 잡은 채로 부른다. --state-file 이 있으면 받은 기록을 원자적으로 저장."""
    path = getattr(ARGS, 'state_file', None)
    if not path:
        return
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({'event_log': S.event_log, 'capture_log': S.capture_log, 'duplicates': S.duplicates,
                   'cmd_seq': S.cmd_seq}, f,
                  ensure_ascii=False)
    os.replace(tmp, path)


def load_state(path):
    if not path or not os.path.isfile(path):
        return
    with open(path, encoding='utf-8') as f:
        st = json.load(f)
    t = time.monotonic()
    S.event_log, S.capture_log = st.get('event_log', []), st.get('capture_log', [])
    S.duplicates = st.get('duplicates', S.duplicates)
    S.cmd_seq = st.get('cmd_seq', 0)       # command_id 를 이어서 발급 (재시작 뒤 cmd-001 을 또 쓰면 로봇이 '이미 실행함'으로 무시)
    for rec in S.event_log:
        b = rec['body']
        S.by_mid[b['message_id']] = b
        if b['type'] == 'emergency_started':
            S.started_at[b['event_id']] = t
            S.current_event = b['event_id']
        elif b['type'] == 'emergency_ended' and S.current_event == b['event_id']:
            S.current_event = None
    S.events, S.captures = len(S.event_log), len(S.capture_log)
    log(f'상태 파일 {path}: 이벤트 {S.events}개·사진 {S.captures}장 이어서 (진행 중 사고 {S.current_event})')


def active_fault(path):
    with S.lock:
        f = S.fault
        if f['mode'] == 'none':
            return None
        if time.monotonic() >= f['until']:
            log(f'장애 주입 해제 ({f["mode"]} 끝)')
            S.fault = {'mode': 'none', 'until': 0.0, 'paths': None}
            return None
        name = path.rsplit('/', 1)[-1]
        if f['paths'] and name not in f['paths']:
            return None
        return f['mode']


def set_fault(req):
    mode = req.get('mode', 'none')
    if mode not in ('none', 'refuse', '503', 'timeout', 'ack_lost'):
        raise ValueError(f'mode={mode}')
    sec = float(req.get('sec', 30))
    with S.lock:
        S.fault = {'mode': mode, 'until': time.monotonic() + sec, 'paths': req.get('paths')}
    log(f'장애 주입: {mode} {sec:.0f}초 paths={req.get("paths") or "전부"}')
    return dict(S.fault, sec=sec)


def log(msg):
    print(f'{now().strftime("%H:%M:%S.%f")[:-3]} {msg}', flush=True)


def validate_hb(b):
    errs = [f'필드 없음: {k}' for k in HB_FIELDS if k not in b]
    if b.get('mode') not in MODES:
        errs.append(f'mode={b.get("mode")}')
    if b.get('nav_state') not in NAV_STATES:
        errs.append(f'nav_state={b.get("nav_state")}')
    if not isinstance(b.get('seq'), int):
        errs.append('seq 가 정수가 아님')
    try:
        if datetime.fromisoformat(str(b.get('ts')).replace('Z', '+00:00')).tzinfo is None:
            errs.append('ts 에 offset 없음')
    except ValueError:
        errs.append(f'ts 형식: {b.get("ts")}')
    if (b.get('pose') is None) != (b.get('room') is None) and b.get('pose') is None:
        errs.append('pose 가 null 인데 room 이 있음')
    if 'docked' in b and not isinstance(b.get('docked'), bool):
        errs.append(f'docked={b.get("docked")}')
    med = b.get('medication')
    if med is not None:
        if not isinstance(med, dict) or not med.get('command_id') or med.get('state') not in MED_STATES:
            errs.append(f'medication={med}')
    return errs


EV_FIELDS = ['event_id', 'message_id', 'robot_id', 'ts', 'type', 'source', 'severity', 'abnormal_type', 'mode',
             'map_id', 'pose', 'room', 'target', 'evidence', 'detail']
EV_TYPES = {'emergency_started', 'arrived', 'nav_failed', 'person_found', 'person_not_found',
            'assessment_updated', 'capture_done', 'emergency_ended'}
EV_ENUMS = {'source': {'robot_camera', 'mmwave', 'watch', 'manual', 'simulation',
                       'activity_alarm'},   # interface G절 제안 (활동 미감지 출동)
            'severity': {'suspected', 'emergency', 'unknown'},
            'abnormal_type': {'fall_suspected', 'abnormal_posture', 'unresponsive', 'help_requested', 'unknown'}}


def validate_event(b):
    errs = [f'필드 없음: {k}' for k in EV_FIELDS if k not in b]
    if b.get('type') not in EV_TYPES:
        errs.append(f'type={b.get("type")}')
    for k, ok in EV_ENUMS.items():
        if b.get(k) not in ok:
            errs.append(f'{k}={b.get(k)}')
    if not re.match(r'^evt-\d{8}-\d{4}$', str(b.get('event_id'))):
        errs.append(f'event_id 형식: {b.get("event_id")}')
    if not re.match(r'^' + re.escape(str(b.get('event_id'))) + r'-\d{2}$', str(b.get('message_id'))):
        errs.append(f'message_id 형식: {b.get("message_id")}')
    if b.get('type') == 'emergency_started' and b.get('evidence') is None \
            and b.get('source') not in ('mmwave', 'simulation', 'activity_alarm'):
        errs.append('emergency_started(robot_camera) 는 evidence 필수')
    return errs


def handle_event(b):
    """→ (code, resp). 같은 message_id·같은 내용은 같은 성공 응답, 다른 내용은 409."""
    t = time.monotonic()
    with S.lock:
        mid = b['message_id']
        old = S.by_mid.get(mid)
        if old is not None:
            if old == b:
                S.duplicates['events'] += 1
                save_state()
                log(f'EVENT 중복 수신 {mid} → 저장 안 함, 같은 성공 응답')
                return 200, {'ok': True, 'message_id': mid, 'duplicate': True}
            return 409, {'error': 'same message_id, different content'}
        S.by_mid[mid] = b
        S.events += 1
        rec = {'rx': now().isoformat(timespec='milliseconds'), 'body': b}
        if b['type'] == 'emergency_started':
            S.current_event = b['event_id']
            S.started_at[b['event_id']] = t
        if b['type'] == 'emergency_started' and b['source'] in ('simulation', 'mmwave'):
            # simulate_mmwave 를 heartbeat 응답에 실어 보낸 뒤 이 이벤트가 오기까지 (경로 A 2초 기준)
            # (거절된 명령 busy_emergency 은 제외)
            for c in S.commands:
                if c['command'] == 'simulate_mmwave' and c.get('sent_mono') and 'start_latency' not in c \
                        and c.get('error') is None:
                    c['start_latency'] = round(t - c['sent_mono'], 3)
                    rec['latency_from_command_sec'] = c['start_latency']
        elif b['type'] == 'emergency_ended' and S.current_event == b['event_id']:
            S.current_event = None
        S.event_log.append(rec)
        save_state()
    ev = b.get('evidence') or {}
    log(f'EVENT {b["type"]} {mid} source={b["source"]} severity={b["severity"]} room={b["room"]} '
        f'target={b["target"]} evidence={ev.get("posture")}/{ev.get("surface")}/{ev.get("activity")}'
        + (f' (명령→수신 {rec["latency_from_command_sec"]}s)' if 'latency_from_command_sec' in rec else ''))
    return 200, {'ok': True, 'message_id': mid}


CAP_FIELDS = ['event_id', 'capture_id', 'robot_id', 'ts', 'seq', 'total', 'pose', 'room', 'detection']


def jpeg_size(data):
    """JPEG SOF 마커에서 (폭, 높이). JPEG 가 아니면 None."""
    if data[:2] != b'\xff\xd8':
        return None
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            return None
        marker, seg = data[i + 1], struct.unpack('>H', data[i + 2:i + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack('>HH', data[i + 5:i + 9])
            return w, h
        i += 2 + seg
    return None


def parse_multipart(content_type, raw):
    """→ {이름: bytes}. 표준 라이브러리 email 파서 (cgi 모듈은 3.13 에서 빠짐)."""
    msg = BytesParser(policy=HTTP).parsebytes(b'Content-Type: ' + content_type.encode() + b'\r\n\r\n' + raw)
    if not msg.is_multipart():
        return {}
    return {part.get_param('name', header='content-disposition'): part.get_payload(decode=True)
            for part in msg.iter_parts()}


def handle_capture(content_type, raw):
    parts = parse_multipart(content_type or '', raw)
    if 'meta' not in parts or 'image' not in parts:
        return 400, {'error': f'multipart 에 meta·image 필요 (받음: {sorted(k for k in parts if k)})'}
    try:
        meta = json.loads(parts['meta'])
    except ValueError:
        return 400, {'error': 'meta 가 JSON 아님'}
    errs = [f'필드 없음: {k}' for k in CAP_FIELDS if k not in meta]
    size = jpeg_size(parts['image'] or b'')
    if size is None:
        errs.append('image 가 JPEG 아님')
    elif size != (640, 480):
        errs.append(f'image 크기 {size} (명세 640x480)')
    if errs:
        log(f'400 capture: {errs}')
        return 400, {'error': errs}
    t = time.monotonic()
    with S.lock:
        if meta['event_id'] not in S.started_at:
            log(f'422 capture: 모르는 event_id {meta["event_id"]} (emergency_started 보다 먼저 옴)')
            return 422, {'error': 'unknown event_id'}
        if any(c['capture_id'] == meta['capture_id'] for c in S.capture_log):
            S.duplicates['captures'] += 1
            save_state()
            return 200, {'ok': True, 'duplicate': True}
        S.captures += 1
        rec = dict(meta, bytes=len(parts['image']), size=list(size),
                   since_started_sec=round(t - S.started_at[meta['event_id']], 2),
                   rx=now().isoformat(timespec='milliseconds'))
        S.capture_log.append(rec)
        save_state()
    if ARGS.capture_dir:
        d = os.path.join(ARGS.capture_dir, meta['event_id'])
        os.makedirs(d, exist_ok=True)
        base = os.path.join(d, f'{meta["seq"]:02d}_{meta["capture_id"][:8]}')
        with open(base + '.jpg', 'wb') as f:
            f.write(parts['image'])
        with open(base + '.json', 'w') as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)
    det = meta.get('detection') or {}
    log(f'CAPTURE {meta["event_id"]} seq={meta["seq"]} {len(parts["image"]) // 1024}KB {size[0]}x{size[1]} '
        f'conf={det.get("confidence")} bbox={det.get("bbox")} (응급 시작 후 {rec["since_started_sec"]}s)')
    return 200, {'ok': True, 'capture_id': meta['capture_id']}


def handle_heartbeat(b):
    t = time.monotonic()
    with S.lock:
        boot, seq = b['boot_id'], b['seq']
        st = S.boots.get(boot)
        note = ''
        if st is None:
            st = S.boots[boot] = {'first_seq': seq, 'last_seq': seq, 'count': 1, 'gaps': 0,
                                  'missing': 0, 'out_of_order': 0, 'first_rx': t}
            note = f' [새 boot_id {boot}, 시작 seq {seq}]'
        else:
            if seq <= st['last_seq']:
                st['out_of_order'] += 1
                note = f' [오래된 seq {seq} ≤ {st["last_seq"]} → 최신 상태로 안 씀]'
            else:
                if seq != st['last_seq'] + 1:
                    st['gaps'] += 1
                    st['missing'] += seq - st['last_seq'] - 1
                    note = f' [seq 누락 {st["last_seq"] + 1}~{seq - 1}]'
                if S.last_rx is not None:
                    S.intervals.append(t - S.last_rx)
                st['last_seq'] = seq
            st['count'] += 1
        docked = b.get('docked')
        med = b.get('medication')
        med_key = (med.get('command_id'), med.get('state')) if isinstance(med, dict) else None
        state_changed = False
        if not note.startswith(' [오래된'):
            S.last_hb = b
            if docked != S.last_docked:
                S.last_docked = docked
                state_changed = True
            if med_key != S.last_med:
                S.last_med = med_key
                state_changed = True
                if med_key is not None:
                    log(f'복약 상태 변경: {med_key[0]} → {med_key[1]}')
        if S.link != 'ok':
            if S.link in ('checking', 'lost'):
                log(f'연결 복구 (끊김 {t - S.last_rx:.1f}s)')
            S.link = 'ok'
        S.last_rx = t

        # 명령 결과 수신 → ACK
        resp = {'command': 'none'}
        cr = b.get('command_result')
        if cr:
            for c in S.commands:
                if c['command_id'] == cr.get('command_id') and c['state'] == 'sent':
                    c['state'] = cr.get('status', 'failed')
                    c['error'] = cr.get('error')
                    log(f'명령 결과 {c["command_id"]} {c["command"]}: {c["state"]} {c["error"] or ""}')
            resp['ack_command_id'] = cr.get('command_id')
        # 대기 명령 하나 싣기 (만료 처리)
        for c in S.commands:
            if c['state'] in ('pending', 'sent'):
                if now() > datetime.fromisoformat(c['expires_at']):
                    c['state'] = 'expired'
                    log(f'명령 만료 {c["command_id"]}')
                    continue
                if c['state'] == 'pending':
                    c['sent_mono'] = time.monotonic()
                c['state'] = 'sent'
                resp.update({k: c[k] for k in ('command_id', 'command', 'event_id', 'expires_at', 'parameters')})
                break

    p = b.get('pose')
    pose = 'null' if p is None else f'({p["x"]:.2f},{p["y"]:.2f})'
    med_str = 'null' if med_key is None else f'{med_key[0]}:{med_key[1]}'
    if ARGS.quiet == 0 or note or state_changed or b['seq'] % ARGS.quiet == 0 or resp.get('command') != 'none':
        log(f'HB {b["robot_id"]} seq={seq} {b["mode"]}/{b["nav_state"]} room={b["room"]} pose={pose} '
            f'docked={docked} med={med_str} '
            f'bat={b["battery"]} cam={b["modules"].get("camera")} nav={b["modules"].get("navigation")}'
            f'{" cr=" + json.dumps(cr) if cr else ""}{note}'
            f'{" → " + resp["command"] if resp["command"] != "none" else ""}')
    if ARGS.log:
        with open(ARGS.log, 'a') as f:
            f.write(json.dumps({'rx': now().isoformat(timespec='milliseconds'), 'body': b}) + '\n')
    return resp


def add_command(req):
    with S.lock:
        return add_command_locked(req)


def add_command_locked(req):
    S.cmd_seq += 1
    ttl = float(req.get('ttl', 60))
    eid = S.current_event if req.get('event_id') == 'current' else req.get('event_id')
    c = {'command_id': f'cmd-{S.cmd_seq:03d}', 'command': req['command'],
         'event_id': eid, 'parameters': req.get('parameters', {}),
         'expires_at': (now() + timedelta(seconds=ttl)).isoformat(timespec='seconds'),
         'state': 'pending', 'error': None}
    S.commands.append(c)
    save_state()
    log(f'명령 등록 {c["command_id"]} {c["command"]} {c["parameters"]} (ttl {ttl:.0f}s)')
    return c


def status():
    with S.lock:
        iv = sorted(S.intervals)
        hb = S.last_hb or {}
        return {
            'link': S.link,
            'since_last_rx_sec': None if S.last_rx is None else round(time.monotonic() - S.last_rx, 1),
            'docked': hb.get('docked'),
            'medication': hb.get('medication'),
            'boots': S.boots,
            'interval_sec': None if not iv else {
                'n': len(iv), 'mean': round(sum(iv) / len(iv), 3), 'p50': round(iv[len(iv) // 2], 3),
                'p99': round(iv[min(len(iv) - 1, int(len(iv) * 0.99))], 3), 'max': round(iv[-1], 3)},
            'last_heartbeat': S.last_hb,
            'commands': S.commands,
            'events': S.events, 'captures': S.captures, 'current_event': S.current_event,
            'duplicates': S.duplicates,
            'fault': {'mode': S.fault['mode'], 'paths': S.fault['paths'],
                      'left_sec': max(0.0, round(S.fault['until'] - time.monotonic(), 1))},
        }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):      # 기본 접속 로그 끔 (우리가 직접 찍음)
        pass

    def _send(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _drop_response(self, code, obj):
        log(f'장애 주입 ack_lost: {self.path} {code} 응답 버림')
        self.close_connection = True

    def _auth(self):
        if self.headers.get('Authorization') != f'Bearer {ARGS.token}':
            log(f'401 {self.path} (Authorization: {self.headers.get("Authorization")})')
            self._send(401, {'error': 'unauthorized'})
            return False
        return True

    def _body(self):
        n = int(self.headers.get('Content-Length') or 0)
        return self.rfile.read(n) if n else b''

    def do_POST(self):
        raw = self._body()
        if not self.path.startswith('/api/'):
            return self._send(404, {'error': 'not found'})
        fault = active_fault(self.path)
        if fault == 'refuse':
            self.close_connection = True               # 응답 없이 끊음 → 클라이언트 연결 오류
            return
        if fault == '503':
            return self._send(503, {'error': 'fault injected'})
        if fault == 'timeout':
            time.sleep(6.0)
            self.close_connection = True
            return
        if fault == 'ack_lost':
            self._send = self._drop_response            # 처리는 하고 응답만 버림
        if not self._auth():
            return
        if ARGS.delay:
            time.sleep(ARGS.delay)
        if self.path == '/api/robot/heartbeat':
            try:
                b = json.loads(raw)
            except ValueError:
                return self._send(400, {'error': 'invalid json'})
            errs = validate_hb(b)
            if errs:
                log(f'400 heartbeat: {errs}')
                return self._send(400, {'error': errs})
            return self._send(200, handle_heartbeat(b))
        if self.path == '/api/robot/events':
            try:
                b = json.loads(raw)
            except ValueError:
                return self._send(400, {'error': 'invalid json'})
            errs = validate_event(b)
            if errs:
                log(f'400 event: {errs}')
                return self._send(400, {'error': errs})
            code, resp = handle_event(b)
            if ARGS.log:
                with open(ARGS.log, 'a') as f:
                    f.write(json.dumps({'rx': now().isoformat(timespec='milliseconds'), 'event': b}) + '\n')
            return self._send(code, resp)
        if self.path == '/api/robot/captures':
            return self._send(*handle_capture(self.headers.get('Content-Type'), raw))
        self._send(404, {'error': 'not found'})
