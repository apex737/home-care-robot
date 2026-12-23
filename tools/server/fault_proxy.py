#!/usr/bin/env python3
"""로봇과 관제 서버 사이에 끼워 통신 장애를 흉내 내는 프록시 (서버 코드는 건드리지 않는다). 표준 라이브러리만 사용.

    python3 tools/server/fault_proxy.py --port 8081 --target http://127.0.0.1:8080
    로봇: ros2 launch tb3_core robot.launch.py server_url:=http://127.0.0.1:8081
    장애 주입: curl -X POST localhost:8081/_fault -d '{"mode":"refuse","sec":30,"paths":["events"]}'

mode  none | refuse(응답 없이 끊음) | 503 | timeout(6초 뒤 끊음) | ack_lost(서버는 처리하고 응답만 버림)
paths 마지막 경로 이름 목록 (heartbeat, events, captures). 생략하면 전부. sec 이 지나면 저절로 풀린다.
"""
import argparse
import json
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODES = {'none', 'refuse', '503', 'timeout', 'ack_lost'}


class FaultProxy(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, addr, target):
        super().__init__(addr, Handler)
        self.target = target.rstrip('/')
        self.lock = threading.Lock()
        self.fault = {'mode': 'none', 'until': 0.0, 'paths': None}

    def set_fault(self, mode='none', sec=30, paths=None):
        if mode not in MODES:
            raise ValueError(f'mode 는 {sorted(MODES)} 중 하나')
        with self.lock:
            self.fault = {'mode': mode, 'until': time.monotonic() + float(sec), 'paths': paths}
        print(f'장애 주입 {mode} {sec}초 {paths or "전체"}', flush=True)

    def active(self, path):
        with self.lock:
            f = self.fault
            if f['mode'] == 'none' or time.monotonic() >= f['until']:
                return None
            return f['mode'] if not f['paths'] or path.rsplit('/', 1)[-1] in f['paths'] else None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _reply(self, code, body, ctype='application/json'):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _handle(self):
        raw = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        if self.path == '/_fault':
            try:
                self.server.set_fault(**json.loads(raw or b'{}'))
                return self._reply(200, b'{"ok":true}')
            except (ValueError, TypeError) as e:
                return self._reply(400, json.dumps({'error': str(e)}).encode())
        mode = self.server.active(self.path)
        if mode == '503':
            return self._reply(503, b'{"error":"fault injected"}')
        if mode == 'timeout':
            time.sleep(6.0)
        if mode in ('refuse', 'timeout'):
            self.close_connection = True
            return None
        req = urllib.request.Request(self.server.target + self.path, data=raw or None, method=self.command)
        for k in ('Authorization', 'Content-Type'):
            if self.headers.get(k):
                req.add_header(k, self.headers[k])
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                code, body, ctype = r.status, r.read(), r.headers.get('Content-Type', 'application/json')
        except urllib.error.HTTPError as e:
            code, body, ctype = e.code, e.read(), e.headers.get('Content-Type', 'application/json')
        except OSError:                        # 서버가 꺼져 있음 → 로봇에게도 연결 오류로 보이게
            self.close_connection = True
            return None
        if mode == 'ack_lost':
            self.close_connection = True
            return None
        return self._reply(code, body, ctype)

    do_GET = do_POST = do_PATCH = _handle


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--port', type=int, default=8081)
    ap.add_argument('--target', default='http://127.0.0.1:8080')
    a = ap.parse_args()
    srv = FaultProxy(('127.0.0.1', a.port), a.target)
    print(f'장애 프록시 127.0.0.1:{a.port} → {a.target}', flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
