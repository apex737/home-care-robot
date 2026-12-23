#!/usr/bin/env python3
"""mmWave 센서 흉내: 로봇 노트북의 TCP 소켓(tb3_core/mmwave_link.py)에 쓰러진 좌표를 보내고 ack 를 받는다.

  python3 tools/mmwave/mmwave_sim.py ping                       # 연결 확인
  python3 tools/mmwave/mmwave_sim.py fall -1.95 0.05            # 낙상 좌표 1건 (map 좌표, m)
  python3 tools/mmwave/mmwave_sim.py fall -1.95 0.05 --repeat 3 # 같은 msg_id 로 3번 (재전송 → duplicate 확인)
  python3 tools/mmwave/mmwave_sim.py bench 20                   # ping 왕복 시간 20번

옵션: --host (기본 127.0.0.1) --port (9100) --sensor (mmw-01) --token (env TB3_MMWAVE_TOKEN)
ack 를 못 받거나 timeout 이면 1초 뒤 같은 msg_id 로 최대 3번 다시 보낸다 (로봇이 중복을 거른다).
"""
import argparse
import json
import os
import socket
import statistics
import sys
import time
from datetime import datetime, timezone


def send(sock, f, obj):
    t0 = time.perf_counter()
    sock.sendall((json.dumps(obj) + '\n').encode())
    line = f.readline()
    if not line:
        raise ConnectionError('로봇이 연결을 끊음')
    return json.loads(line), (time.perf_counter() - t0) * 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['ping', 'fall', 'bench'])
    ap.add_argument('args', nargs='*')
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=9100)
    ap.add_argument('--sensor', default='mmw-01')
    ap.add_argument('--token', default=os.environ.get('TB3_MMWAVE_TOKEN', ''))
    ap.add_argument('--repeat', type=int, default=1)
    a = ap.parse_args()

    sock = socket.create_connection((a.host, a.port), timeout=10)
    f = sock.makefile('rb')
    if a.cmd == 'ping':
        r, ms = send(sock, f, {'type': 'ping'})
        print(f'{r}  {ms:.1f}ms')
    elif a.cmd == 'bench':
        n = int(a.args[0]) if a.args else 20
        ms = [send(sock, f, {'type': 'ping'})[1] for _ in range(n)]
        print(f'ping {n}회: 중앙값 {statistics.median(ms):.2f}ms, 최대 {max(ms):.2f}ms')
    else:
        if len(a.args) != 2:
            sys.exit('fall X Y 가 필요함')
        mid = f'{a.sensor}-{datetime.now().strftime("%H%M%S%f")[:-3]}'
        msg = {'type': 'fall', 'msg_id': mid, 'sensor_id': a.sensor, 'x': float(a.args[0]), 'y': float(a.args[1]),
               'ts': datetime.now(timezone.utc).astimezone().isoformat(timespec='milliseconds')}
        if a.token:
            msg['token'] = a.token
        for i in range(max(1, a.repeat)):
            for attempt in range(3):
                r, ms = send(sock, f, msg)
                print(f'[{i + 1}] {json.dumps(r, ensure_ascii=False)}  {ms:.1f}ms')
                if r.get('status') != 'timeout':
                    break
                time.sleep(1.0)
    sock.close()


if __name__ == '__main__':
    main()
