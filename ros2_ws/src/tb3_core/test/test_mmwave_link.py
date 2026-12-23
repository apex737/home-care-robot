"""mmWave 센서 → 로봇 TCP 소켓 (tb3_core/mmwave_link.py) 시험. 실제 소켓을 localhost 에 열어 주고받는다."""
import json
import socket
import threading
import time

import pytest

from tb3_core.lights import Lights, dispatch_clip_for
from tb3_core.mmwave_link import MmwaveLink, parse_message


# ------------------------------------------------------------------ 메시지 검사
def test_parse_fall_ok():
    msg, err = parse_message('{"type":"fall","msg_id":"m1","sensor_id":"mmw-01","x":-1.95,"y":"0.05"}')
    assert err is None
    assert msg == {'type': 'fall', 'msg_id': 'm1', 'sensor_id': 'mmw-01', 'x': -1.95, 'y': 0.05, 'ts': None}


@pytest.mark.parametrize('line', [
    'not json', '[1,2]', '{"type":"hello"}', '{"type":"fall","x":1,"y":2}',          # msg_id 없음
    '{"type":"fall","msg_id":"m","x":"a","y":2}', '{"type":"fall","msg_id":"m","x":NaN,"y":2}',
    '{"type":"fall","msg_id":"' + 'a' * 65 + '","x":1,"y":2}',
])
def test_parse_rejects_bad(line):
    assert parse_message(line) == (None, 'invalid_message')


def test_parse_token():
    line = '{"type":"fall","msg_id":"m1","x":0,"y":0,"token":"abc"}'
    assert parse_message(line, token='abc')[1] is None
    assert parse_message(line, token='xyz') == (None, 'unauthorized')
    assert parse_message('{"type":"ping"}', token='xyz') == ({'type': 'ping'}, None)   # ping 은 토큰 없이


# ------------------------------------------------------------------ 실제 소켓
class _Client:
    def __init__(self, port):
        self.s = socket.create_connection(('127.0.0.1', port), timeout=5)
        self.f = self.s.makefile('rb')

    def ask(self, obj_or_line):
        line = obj_or_line if isinstance(obj_or_line, str) else json.dumps(obj_or_line)
        self.s.sendall(line.encode() + b'\n')
        return json.loads(self.f.readline())

    def close(self):
        self.s.close()


@pytest.fixture
def link():
    handled = []
    state = {'reply': ('accepted', None, 'evt-1')}
    lk = MmwaveLink('127.0.0.1', 0, reply_timeout=2.0)
    lk.start()
    stop = threading.Event()

    def handler(msg):
        handled.append(msg)
        return state['reply']

    def node_timer():                       # 노드 0.2초 타이머 흉내
        while not stop.is_set():
            lk.drain(handler)
            time.sleep(0.05)
    t = threading.Thread(target=node_timer, daemon=True)
    t.start()
    yield lk, handled, state
    stop.set()
    lk.close()


def _fall(mid='m1', x=-1.95, y=0.05):
    return {'type': 'fall', 'msg_id': mid, 'sensor_id': 'mmw-01', 'x': x, 'y': y}


def test_fall_accepted_and_handled_on_node_thread(link):
    lk, handled, _ = link
    c = _Client(lk.port)
    r = c.ask(_fall())
    assert r == {'type': 'ack', 'msg_id': 'm1', 'status': 'accepted', 'event_id': 'evt-1', 'error': None}
    assert [m['msg_id'] for m in handled] == ['m1']
    assert c.ask({'type': 'ping'}) == {'type': 'pong'}
    c.close()


def test_duplicate_returns_first_result_without_rerun(link):
    """센서가 ack 를 못 받아 같은 msg_id 를 재전송해도 출동은 한 번, 처음 결과를 그대로 돌려준다."""
    lk, handled, state = link
    c = _Client(lk.port)
    assert c.ask(_fall('m2'))['status'] == 'accepted'
    state['reply'] = ('rejected', 'busy_emergency', None)
    r = c.ask(_fall('m2'))
    assert r['status'] == 'duplicate' and r['event_id'] == 'evt-1' and r['error'] is None
    assert len(handled) == 1
    c.close()


def test_rejected_reason_is_sent_back(link):
    lk, handled, state = link
    state['reply'] = ('rejected', 'busy_emergency', None)
    c = _Client(lk.port)
    r = c.ask(_fall('m3'))
    assert r['status'] == 'rejected' and r['error'] == 'busy_emergency'
    r = c.ask('{"type":"fall","msg_id":"m4","x":"oops","y":0}')
    assert r == {'type': 'ack', 'msg_id': 'm4', 'status': 'rejected', 'event_id': None, 'error': 'invalid_message'}
    assert [m['msg_id'] for m in handled] == ['m3']      # 형식 오류는 노드까지 안 감
    c.close()


def test_handler_exception_becomes_internal_error(link):
    lk, handled, state = link
    state['reply'] = None                    # 언패킹 실패 → 예외
    c = _Client(lk.port)
    r = c.ask(_fall('m5'))
    assert r['status'] == 'rejected' and r['error'] == 'internal_error'
    c.close()


def test_timeout_then_retry_gets_result():
    """노드가 바빠 제때 처리 못 하면 timeout, 같은 msg_id 재전송 → 결과를 받는다 (출동은 한 번)."""
    lk = MmwaveLink('127.0.0.1', 0, reply_timeout=0.3)
    lk.start()
    try:
        c = _Client(lk.port)
        assert c.ask(_fall('m6'))['status'] == 'timeout'
        calls = []
        lk.drain(lambda m: calls.append(m) or ('accepted', None, 'evt-9'))
        r = c.ask(_fall('m6'))
        assert r['status'] == 'duplicate' and r['event_id'] == 'evt-9'
        assert len(calls) == 1
        c.close()
    finally:
        lk.close()


def test_token_required():
    lk = MmwaveLink('127.0.0.1', 0, token='secret', reply_timeout=0.5)
    lk.start()
    try:
        c = _Client(lk.port)
        assert c.ask(_fall('m7'))['error'] == 'unauthorized'
        c.close()
    finally:
        lk.close()


def test_two_lines_in_one_packet_and_split_line(link):
    lk, handled, _ = link
    s = socket.create_connection(('127.0.0.1', lk.port), timeout=5)
    f = s.makefile('rb')
    s.sendall((json.dumps(_fall('a1')) + '\n' + json.dumps({'type': 'ping'}) + '\n').encode())
    assert json.loads(f.readline())['status'] == 'accepted'
    assert json.loads(f.readline()) == {'type': 'pong'}
    line = json.dumps(_fall('a2')).encode() + b'\n'
    s.sendall(line[:10])
    time.sleep(0.1)
    s.sendall(line[10:])
    assert json.loads(f.readline())['msg_id'] == 'a2'
    s.close()


def test_too_long_line_closes():
    lk = MmwaveLink('127.0.0.1', 0)
    lk.start()
    try:
        s = socket.create_connection(('127.0.0.1', lk.port), timeout=5)
        s.sendall(b'x' * 5000)
        r = json.loads(s.makefile('rb').readline())
        assert r['error'] == 'line_too_long'
        s.close()
    finally:
        lk.close()


# ------------------------------------------------------------------ source=mmwave 가 경로 A 와 같게 다뤄지는지
def test_mmwave_source_gets_dispatch_notice_and_night_light():
    assert dispatch_clip_for('mmwave') == 'dispatch_notice'
    L = Lights(night_light=True)
    assert ('light', True) in L.update(emergency=True, source='mmwave', night=True, dark=False)
