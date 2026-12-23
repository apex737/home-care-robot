#!/usr/bin/env python3
"""로봇의 실제 전송 코드(tb3_core)를 진짜 관제 서버에 붙여 보는 시험. ROS·Gazebo 불필요, 약 1분.

    HOMECARE_PORT=18080 HOMECARE_DB_PORT=13307 HOMECARE_RUN=/tmp/homecare-test bash tools/server/server.sh start
    python3 tools/server/contract_test.py http://127.0.0.1:18080
시험용 사고를 서버에 남기고 로봇 상태를 덮어쓰므로 시연 서버에는 쓰지 않는다 (로봇이 온라인이면 거절).
확인: 인증, heartbeat 필드, 명령 4종의 등록→전달→결과→ACK, 이벤트 순서·중복, 끊김·503·ACK 유실 복구, 사진 저장, 연결 상태 판정
"""
import os
import random
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '../../ros2_ws/src/tb3_core')]
import requests  # noqa: E402
from client import ApiError, Client  # noqa: E402
from fault_proxy import FaultProxy  # noqa: E402
from tb3_core.captures import CaptureUploader  # noqa: E402
from tb3_core.events import EventSender, Incident  # noqa: E402
from tb3_core.heartbeat import CommandTracker, HeartbeatBuilder  # noqa: E402
from tb3_core.outbox import Outbox  # noqa: E402

TOKEN = os.environ.get('TB3_SERVER_TOKEN', 'dev-tb3-01-token')
FAILS = []


def check(name, ok, note=''):
    print(f'{"OK  " if ok else "FAIL"} {name} {note}', flush=True)
    if not ok:
        FAILS.append(name)


def wait(cond, sec=15.0):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        r = cond()
        if r:
            return r
        time.sleep(0.1)
    return None


class Robot:
    """robot_node 가 하는 통신만: 1초 heartbeat, 명령 처리, 이벤트·사진 큐."""

    def __init__(self, base):
        self.base, self.got = base, []
        self.state = dict(mode='idle', pose=(0.1, -0.2, 0.0), room='living', nav_state='idle', docked=True)
        self.hb = HeartbeatBuilder('tb3-01', 'home-01')
        names = ('simulate_mmwave', 'check_resident', 'medication_reminder', 'end_emergency')
        self.cmds = CommandTracker({n: self._take for n in names})
        self.box = Outbox(':memory:')
        self.ev = EventSender(base + '/api/robot/events', TOKEN, self.box, timeout_sec=1.0, backoff_max=1.0,
                              on_link=lambda: self.up.wake())
        self.up = CaptureUploader(base + '/api/robot/captures', TOKEN, self.ev.is_acked, self.box)
        self.on = threading.Event()
        self.on.set()
        threading.Thread(target=self._loop, daemon=True).start()

    def _take(self, resp):
        self.got.append(resp)
        return ('completed', None) if resp['command'] != 'simulate_mmwave' or self.state['mode'] != 'emergency' \
            else ('failed', 'busy_emergency')

    def _loop(self):
        while True:
            self.on.wait()
            body = self.hb.build(command_result=self.cmds.result_to_report(), **self.state)
            try:
                r = requests.post(self.base + '/api/robot/heartbeat', json=body, timeout=1.0,
                                  headers={'Authorization': f'Bearer {TOKEN}'})
                if r.status_code == 200:
                    self.cmds.on_response(r.json())
                else:
                    check('heartbeat 응답', False, f'{r.status_code} {r.text[:200]}')
            except requests.RequestException:
                pass
            time.sleep(0.5)


def jpeg():
    import cv2
    import numpy as np
    return cv2.imencode('.jpg', np.random.default_rng(1).integers(0, 255, (480, 640, 3), np.uint8))[1].tobytes()


def main(url):
    c = Client(url)
    r = c.robot()
    if r and r['connection_state'] == 'online':
        sys.exit('이 서버에 로봇이 붙어 있습니다. 시험용 서버를 따로 켜세요 (위 사용법).')
    c.begin()
    proxy = FaultProxy(('127.0.0.1', 0), url)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{proxy.server_port}'

    bad = requests.post(url + '/api/robot/heartbeat', json={}, headers={'Authorization': 'Bearer wrong'}, timeout=3)
    check('틀린 토큰은 401', bad.status_code == 401, str(bad.status_code))

    bot = Robot(base)
    h = wait(c.heartbeat)
    check('heartbeat → 최신 상태', bool(h and h['mode'] == 'idle' and h['docked'] is True
                                  and h['pose'] == {'x': 0.1, 'y': -0.2, 'yaw': 0.0} and c.link() == 'ok'), str(h and h['pose']))

    # 명령: 등록 → heartbeat 응답 → 로봇 처리 → 결과 → SSE
    for name, prm in (('medication_reminder', None), ('check_resident', None), ('simulate_mmwave', {'x': 1.5, 'y': 0.0})):
        k = c.command(name, prm)
        res = wait(lambda: c.command_result(k['command_id']), 6)
        got = [g for g in bot.got if g['command_id'] == k['command_id']]
        check(f'명령 {name}', bool(res and res['state'] == 'completed' and len(got) == 1 and
                                 (prm is None or got[0]['parameters'] == prm)), str(res))
    try:
        c.command('no_such_command')
        check('모르는 명령은 400', False)
    except ApiError as e:
        check('모르는 명령은 400', '400' in str(e))

    # 응급: 이벤트가 끊긴 동안 쌓였다가 순서대로 한 번씩
    eid = f'evt-1999{random.randint(0, 9999):04d}-{random.randint(1, 9999):04d}'
    inc = Incident(eid, 'simulation', 'tb3-01', 'home-01')

    def ev(t, severity='suspected', **kw):
        bot.ev.enqueue(inc.event(t, severity=severity, abnormal_type='fall_suspected', mode='emergency',
                                 pose=(0.0, 0.0, 0.0), room='living', target=(1.5, 0.0), **kw))

    def types():
        return [e['type'] for e in c.events() if e['event_id'] == eid]

    bot.state.update(mode='emergency', docked=False, nav_state='moving', event_id=eid)
    proxy.set_fault('refuse', 60, ['events', 'captures'])
    ev('emergency_started')
    ev('arrived')
    meta = {'event_id': eid, 'capture_id': f'00000000-0000-0000-0000-{random.randint(0, 10**12 - 1):012d}',
            'robot_id': 'tb3-01', 'ts': bot.hb.build(**bot.state)['ts'], 'seq': 1, 'total': None,
            'pose': {'x': 1.0, 'y': 0.0, 'yaw': 0.0}, 'room': 'living',
            'detection': {'detected': True, 'confidence': 0.8, 'bbox': [1, 2, 3, 4]}}
    img = jpeg()
    bot.up.enqueue(meta, img, f'{eid}-01')
    time.sleep(2)
    check('끊긴 동안 서버에 없음, 큐에 남음', types() == [] and bot.ev.pending() == 2)
    proxy.set_fault('none')
    check('복구 뒤 순서대로 도착', bool(wait(lambda: types() == ['emergency_started', 'arrived'])), str(types()))
    proxy.set_fault('ack_lost', 2, ['events'])
    ev('person_found', evidence=None)
    time.sleep(1)
    check('ACK 유실: 재전송해도 한 번만 저장', bool(wait(lambda: bot.ev.pending() == 0)) and types().count('person_found') == 1)
    proxy.set_fault('503', 2, ['events'])
    ev('assessment_updated', severity='emergency', evidence={'posture': 'lying', 'surface': 'floor',
                                                            'activity': 'stationary', 'voice_response': 'unknown'})
    ev('capture_done', detail={'total': 1, 'reason': None})
    check('503 복구', bool(wait(lambda: types()[-1] == 'capture_done')), str(types()))
    caps = wait(lambda: [p for p in c.captures() if p['event_id'] == eid]) or []
    check('사진 저장 (내려받은 크기 = 보낸 크기)', len(caps) == 1 and caps[0]['bytes'] == len(img)
          and caps[0]['size'] == [640, 480] and caps[0]['detection']['confidence'] == 0.8, str(caps)[:160])

    k = c.command('simulate_mmwave', {'x': 0.0, 'y': 0.0})
    res = wait(lambda: c.command_result(k['command_id']), 6)
    check('로봇의 거절 사유 전달', bool(res and (res['state'], res['error']) == ('failed', 'busy_emergency')), str(res))
    k = c.end_emergency()
    check('end_emergency 가 진행 중인 사고를 찾음', k['event_id'] == eid, k['event_id'])
    check('end_emergency 결과', bool(wait(lambda: c.command_result(k['command_id']), 6)))
    ev('emergency_ended')
    bot.state.update(mode='idle', nav_state='idle', event_id=None)
    check('사고 종료', bool(wait(lambda: types()[-1] == 'emergency_ended' and c.heartbeat()['event_id'] is None
                            and c.current_event() != eid)))
    seqs = [int(e['message_id'].rsplit('-', 1)[1]) for e in c.events() if e['event_id'] == eid]
    check('message_id 연속·중복 없음', seqs == list(range(1, 7)), str(seqs))

    bot.on.clear()
    t = time.monotonic()
    first = wait(lambda: c.link() == 'checking', 16) and time.monotonic() - t
    lost = wait(lambda: c.link() == 'lost', 25) and time.monotonic() - t
    check('10초 checking · 30초 lost', bool(first and lost and 9 <= first <= 14 and 29 <= lost <= 34),
          f'{first and round(first, 1)}s, {lost and round(lost, 1)}s')
    bot.on.set()
    check('다시 ok', bool(wait(lambda: c.link() == 'ok', 5)))
    print(f'실패 {len(FAILS)}개 {FAILS or ""}')
    return bool(FAILS)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1].rstrip('/')))
