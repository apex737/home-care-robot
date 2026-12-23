"""mmWave 센서 → 로봇 TCP 소켓 (경로 A 의 실센서 입력, 인터페이스 정의표 1번 "감지 즉시").

데모 버튼(서버 → heartbeat 응답 simulate_mmwave)은 서버를 거쳐 최대 heartbeat 주기만큼 늦다.
센서는 같은 공유기 안의 로봇 노트북에 TCP 로 바로 붙어 쓰러진 좌표를 보낸다. 로봇이 서버(listen) 쪽이다.

프로토콜: TCP, 한 줄에 JSON 하나 (UTF-8, '\\n' 으로 끝). 한 연결로 여러 메시지를 보내도 된다.

  센서 → 로봇
    {"type": "fall", "msg_id": "mmw01-000123", "sensor_id": "mmw-01", "x": -1.95, "y": 0.05,
     "ts": "2026-12-23T15:00:00+09:00", "token": "<설정했을 때만>"}
    {"type": "ping"}

  로봇 → 센서 (받은 줄마다 한 줄)
    {"type": "ack", "msg_id": "mmw01-000123", "status": "accepted", "event_id": "evt-...", "error": null}
    {"type": "pong"}

  status
    accepted   응급 시작 (서버에 emergency_started source=mmwave 를 보냄)
    rejected   실행 안 함. error: busy_emergency / target_out_of_map / nav2_unavailable /
               invalid_message / unauthorized / line_too_long / internal_error
    duplicate  같은 msg_id 를 이미 받음. 처음 결과(event_id·error)를 그대로 돌려줌 → 센서는 안심하고 재전송해도 된다
    timeout    로봇이 제때 처리하지 못함. 같은 msg_id 로 다시 보내면 결과를 받는다

좌표는 map 좌표계(m). ROS 를 쓰지 않는 순수 파이썬이라 단위 시험에서 바로 돌린다.
소켓 스레드는 메시지를 큐에 넣기만 하고, 실제 처리(handler)는 노드 타이머 스레드가 drain() 으로 한다.
"""
import json
import math
import queue
import socket
import threading

MAX_LINE = 4096
STATUSES = ('accepted', 'rejected', 'duplicate', 'timeout')


def parse_message(line, token=None):
    """한 줄 → (msg, error). msg 는 type 별로 검사를 마친 dict, error 는 거절 코드 문자열."""
    try:
        msg = json.loads(line)
    except (ValueError, UnicodeDecodeError):
        return None, 'invalid_message'
    if not isinstance(msg, dict):
        return None, 'invalid_message'
    kind = msg.get('type')
    if kind == 'ping':
        return {'type': 'ping'}, None
    if kind != 'fall':
        return None, 'invalid_message'
    if token and msg.get('token') != token:
        return None, 'unauthorized'
    mid = msg.get('msg_id')
    if not isinstance(mid, str) or not mid or len(mid) > 64:
        return None, 'invalid_message'
    try:
        x, y = float(msg['x']), float(msg['y'])
    except (KeyError, TypeError, ValueError):
        return None, 'invalid_message'
    if not (math.isfinite(x) and math.isfinite(y)):
        return None, 'invalid_message'
    sid = msg.get('sensor_id')
    return {'type': 'fall', 'msg_id': mid, 'sensor_id': str(sid) if sid is not None else None,
            'x': x, 'y': y, 'ts': msg.get('ts')}, None


def ack(msg_id, status, event_id=None, error=None):
    return {'type': 'ack', 'msg_id': msg_id, 'status': status, 'event_id': event_id, 'error': error}


class _Pending:
    def __init__(self, msg):
        self.msg = msg
        self.done = threading.Event()
        self.result = None       # (status, error, event_id)


class MmwaveLink:
    """TCP 소켓 서버. start() 로 열고, 노드 타이머에서 drain(handler) 를 부른다.

    handler(msg) → (status, error, event_id), status 는 'accepted' 또는 'rejected'.
    """

    def __init__(self, host='0.0.0.0', port=9100, token=None, reply_timeout=3.0, max_seen=200,
                 max_clients=4, logger=None):
        self.host, self.port = host, int(port)
        self.token = token or None
        self.reply_timeout = reply_timeout
        self.max_clients = max_clients
        self.log = logger or (lambda msg: None)
        self._q = queue.Queue()
        self._lock = threading.Lock()
        self._seen = {}          # msg_id → (status, error, event_id), 오래된 것부터 (dict 는 넣은 순서 유지)
        self._max_seen = max_seen
        self._inflight = {}      # msg_id → _Pending (처리 대기 중)
        self._stop = threading.Event()
        self._srv = None
        self._clients = set()
        self.stats = {'connections': 0, 'messages': 0, 'accepted': 0, 'rejected': 0, 'duplicate': 0}

    # ------------------------------------------------------------------ 열기·닫기
    def start(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, self.port))
        srv.listen(self.max_clients)
        srv.settimeout(0.5)
        self._srv = srv
        self.port = srv.getsockname()[1]      # port=0 이면 OS 가 고른 번호 (시험용)
        threading.Thread(target=self._accept_loop, name='mmwave-accept', daemon=True).start()
        self.log(f'[mmWave 소켓] {self.host}:{self.port} 에서 센서 연결 대기'
                 + (' (토큰 확인)' if self.token else ''))
        return self.port

    def close(self):
        self._stop.set()
        if self._srv is not None:
            try:
                self._srv.close()
            except OSError:
                pass
        with self._lock:
            clients = list(self._clients)
        for c in clients:
            try:
                c.close()
            except OSError:
                pass

    def connected(self):
        with self._lock:
            return len(self._clients)

    # ------------------------------------------------------------------ 노드 스레드
    def drain(self, handler):
        """큐에 쌓인 fall 메시지를 처리한다 (노드 타이머 스레드에서). 처리한 개수를 돌려준다."""
        n = 0
        while True:
            try:
                p = self._q.get_nowait()
            except queue.Empty:
                return n
            try:
                status, error, eid = handler(p.msg)
                if status not in ('accepted', 'rejected'):
                    status, error = 'rejected', 'internal_error'
            except Exception as e:      # 핸들러 버그가 노드 루프를 죽이지 않게
                self.log(f'[mmWave 소켓] {p.msg.get("msg_id")} 처리 중 오류: {type(e).__name__}: {e}')
                status, error, eid = 'rejected', 'internal_error', None
            p.result = (status, error, eid)
            with self._lock:
                self._remember(p.msg['msg_id'], p.result)
                self._inflight.pop(p.msg['msg_id'], None)
                self.stats[status] += 1
            p.done.set()
            n += 1

    # ------------------------------------------------------------------ 소켓 스레드
    def _accept_loop(self):
        while not self._stop.is_set():
            try:
                conn, addr = self._srv.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            with self._lock:
                full = len(self._clients) >= self.max_clients
                if not full:
                    self._clients.add(conn)
                    self.stats['connections'] += 1
            if full:
                self.log(f'[mmWave 소켓] {addr[0]} 연결 거절 (동시 {self.max_clients}개 초과)')
                conn.close()
                continue
            self.log(f'[mmWave 소켓] 센서 연결 {addr[0]}:{addr[1]}')
            threading.Thread(target=self._client_loop, args=(conn, addr), name='mmwave-client',
                             daemon=True).start()

    def _client_loop(self, conn, addr):
        conn.settimeout(0.5)
        buf = b''
        try:
            while not self._stop.is_set():
                try:
                    chunk = conn.recv(4096)
                except socket.timeout:
                    continue
                if not chunk:
                    break
                buf += chunk
                while b'\n' in buf:
                    line, buf = buf.split(b'\n', 1)
                    line = line.strip()
                    if line:
                        self._send(conn, self._handle_line(line))
                if len(buf) > MAX_LINE:
                    self._send(conn, ack(None, 'rejected', error='line_too_long'))
                    break
        except OSError:
            pass
        finally:
            with self._lock:
                self._clients.discard(conn)
            try:
                conn.close()
            except OSError:
                pass
            self.log(f'[mmWave 소켓] 센서 연결 끊김 {addr[0]}:{addr[1]}')

    def _handle_line(self, line):
        msg, err = parse_message(line.decode('utf-8', errors='replace'), self.token)
        with self._lock:
            self.stats['messages'] += 1
        if err:
            mid = None
            try:
                raw = json.loads(line)
                mid = raw.get('msg_id') if isinstance(raw, dict) else None
            except ValueError:
                pass
            with self._lock:
                self.stats['rejected'] += 1
            self.log(f'[mmWave 소켓] 거절 {err}: {line[:120]!r}')
            return ack(mid if isinstance(mid, str) else None, 'rejected', error=err)
        if msg['type'] == 'ping':
            return {'type': 'pong'}
        mid = msg['msg_id']
        with self._lock:
            prev = self._seen.get(mid)
            pending = self._inflight.get(mid)
            if prev is None and pending is None:
                pending = _Pending(msg)
                self._inflight[mid] = pending
                self._q.put(pending)
                first = True
            else:
                first = False
        if prev is not None:
            with self._lock:
                self.stats['duplicate'] += 1
            return ack(mid, 'duplicate', event_id=prev[2], error=prev[1])
        if first:
            self.log(f'[mmWave 소켓] 낙상 좌표 수신 {mid} 센서={msg["sensor_id"]} ({msg["x"]:.2f}, {msg["y"]:.2f})')
        if not pending.done.wait(self.reply_timeout):
            return ack(mid, 'timeout')
        status, error, eid = pending.result
        if not first:
            with self._lock:
                self.stats['duplicate'] += 1
            return ack(mid, 'duplicate', event_id=eid, error=error)
        return ack(mid, status, event_id=eid, error=error)

    def _remember(self, mid, result):
        self._seen[mid] = result
        while len(self._seen) > self._max_seen:
            self._seen.pop(next(iter(self._seen)))

    @staticmethod
    def _send(conn, obj):
        conn.sendall((json.dumps(obj, ensure_ascii=False) + '\n').encode('utf-8'))
