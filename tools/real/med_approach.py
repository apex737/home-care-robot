#!/usr/bin/env python3
"""복약 배달 마지막 접근 (노트북): 보는 자리에서 서 있는 사람을 찾아 정면으로 돌고, 앞 GAP(기본 5cm)까지 천천히 다가간다.

    python3 tools/real/med_approach.py [--gap 0.05] [--go]     --go 없으면 찾기·거리 확인만
- 방향: 비전 /person_observation 의 사람 박스 가운데 (리얼센스 fx 606, cx 327)
- 거리: 라이다 정면 ±8° 최솟값. 리얼센스가 범퍼보다 튀어나와 라이다 0.187m 에서 앞이 닿음(12/22 벽 실측) → 멈춤 = 0.187 + GAP
- 명령은 /cmd_vel_laptop + /nav_beat (Pi nav_guard.py 가 검사해서 냄. 중계기 정지 거리 라이다 0.213 < 멈춤 0.237 이라 겹치지 않음)
- 사람이 라이다에 안 잡히면(정면이 사람 거리보다 훨씬 멀면) 다가가지 않음
"""
import argparse, json, math, time

import rclpy
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from rclpy.qos import qos_profile_sensor_data as Q
from sensor_msgs.msg import LaserScan
from std_msgs.msg import Header, String

FX, CX, CONTACT = 606.3, 327.4, 0.187


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--gap', type=float, default=0.05); ap.add_argument('--go', action='store_true')
    ap.add_argument('--max', type=float, default=0.9, help='최대 전진 (m)'); a = ap.parse_args()
    rclpy.init(); n = rclpy.create_node('med_approach'); st = {'scan': None, 'obs': None, 'obs_t': 0.0, 'odom': None}
    n.create_subscription(LaserScan, '/scan', lambda m: st.update(scan=m), Q)
    n.create_subscription(String, '/person_observation', lambda m: st.update(obs=json.loads(m.data), obs_t=time.time()), 10)
    n.create_subscription(Odometry, '/odom', lambda m: st.update(odom=(m.pose.pose.position.x, m.pose.pose.position.y)), Q)
    pub = n.create_publisher(Twist, '/cmd_vel_laptop', 10); beat = n.create_publisher(Header, '/nav_beat', 1)
    n.create_timer(.1, lambda: beat.publish(Header(stamp=n.get_clock().now().to_msg())))

    def spin(t):
        e = time.time() + t
        while time.time() < e: rclpy.spin_once(n, timeout_sec=.02)

    def send(v, w):
        t = Twist(); t.linear.x, t.angular.z = float(v), float(w); pub.publish(t)

    def stop():
        for _ in range(5): send(0, 0); spin(.04)

    def front(deg=8):
        m = st['scan']
        if m is None: return None
        v = [r for i, r in enumerate(m.ranges) if math.isfinite(r) and r > .12
             and abs(math.remainder(m.angle_min + i * m.angle_increment, 2 * math.pi)) <= math.radians(deg)]
        return min(v) if v else 9.0

    def person(fresh=.6):
        o = st['obs']
        if not o or time.time() - st['obs_t'] > fresh or not o.get('detected') or (o.get('confidence') or 0) < .55 or not o.get('box'):
            return None
        b, sz = o['box'], o.get('image_size') or [640, 480]
        u = (b[0] + b[2]) / 2 * 640 / sz[0]
        return -math.atan((u - CX) / FX), o                     # + 왼쪽 (로봇 좌회전 방향)

    e = time.time() + 8
    while time.time() < e and st['scan'] is None: spin(.2)
    if st['scan'] is None: raise SystemExit('/scan 이 안 들어옴 (8초)')
    p, t0 = None, time.time()
    while time.time() - t0 < 8 and p is None:
        spin(.2); p = person()
    if p is None: raise SystemExit('사람을 못 찾음 (8초)')
    stopd = CONTACT + a.gap
    print(f'사람 확인: 방향 {math.degrees(p[0]):+.1f}°, 자세 {p[1].get("posture")}, 확신도 {p[1].get("confidence"):.2f}, 라이다 정면 {front():.3f}m, 멈출 거리 {stopd:.3f}m', flush=True)
    if not a.go:
        return
    try:
        # 1) 사람 쪽으로 회전 (조금 돌고 멈춰서 다시 봄: 영상이 0.2~0.3초 늦음)
        for _ in range(8):
            p = person(.4)
            if p is None: spin(.5); continue
            if abs(p[0]) < math.radians(3): break
            w = max(-.3, min(.3, 1.2 * p[0])); dt = min(.8, abs(p[0]) / abs(w))
            e = time.time() + dt
            while time.time() < e: send(0, w); spin(.05)
            stop(); spin(.6)
        f0 = front(); p = person(1.0)
        print(f'정면 맞춤: 사람 방향 {math.degrees(p[0]) if p else float("nan"):+.1f}°, 라이다 정면 {f0:.3f}m', flush=True)
        if f0 > 1.5: raise SystemExit('라이다 정면에 아무것도 없음 → 사람이 라이다 높이보다 낮거나 옆에 있음, 다가가지 않음')
        # 2) 직진: 사람 박스로 방향 보정, 라이다로 멈춤
        x0, last = st['odom'], time.time()
        while True:
            spin(.05); f = front()
            if f <= stopd: break
            if math.dist(x0, st['odom']) > a.max: print('최대 전진 거리 도달', flush=True); break
            p = person(.5); w = 0.0 if p is None else max(-.15, min(.15, .8 * p[0]))
            v = .05 if f - stopd > .12 else .02
            send(v, w)
            if time.time() - last > 1: last = time.time(); print(f'  정면 {f:.3f}m 속도 {v:.2f} 회전 {w:+.2f} 사람 {"O" if p else "X"}', flush=True)
        stop(); spin(1.0)
        f = front(); p = person(1.0)
        print(f'도착: 라이다 정면 {f:.3f}m → 앞 틈 약 {100 * (f - CONTACT):.1f}cm, 전진 {math.dist(x0, st["odom"]):.2f}m, 사람 방향 '
              f'{math.degrees(p[0]) if p else float("nan"):+.1f}°', flush=True)
    finally:
        stop()


if __name__ == '__main__':
    main()
