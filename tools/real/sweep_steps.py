#!/usr/bin/env python3
"""제자리에서 지도 방향 START° → END° 를 STEP° 씩 끊어 돌며 각 방향에서 HOLD 초 멈춤 (안전 중계기 /cmd_vel_laptop 경유).

    python3 tools/real/sweep_steps.py 90 -30 20 3.5     # 0시(+y) → 4시, 20° 씩, 3.5초 멈춤
멈춘 화면을 VLM(vlm_look.py)·YOLO 가 보게 하려는 것 (돌면서 찍으면 흔들림). 방향은 AMCL 로 시작, 그 뒤는 오도메트리로 잼.
"""
import math, sys, time

import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped, Twist
from nav_msgs.msg import Odometry
from rclpy.qos import DurabilityPolicy, QoSProfile, qos_profile_sensor_data as Q


def yaw(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


def main():
    start, end, step, hold = (float(v) for v in sys.argv[1:5])
    rclpy.init(); n = rclpy.create_node('sweep_steps'); s = {}
    pub = n.create_publisher(Twist, '/cmd_vel_laptop', 10)
    n.create_subscription(Odometry, '/odom', lambda m: s.update(o=yaw(m.pose.pose.orientation)), Q)
    n.create_subscription(PoseWithCovarianceStamped, '/amcl_pose', lambda m: s.update(a=yaw(m.pose.pose.orientation)),
                          QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))
    t_end = time.time() + 10
    while time.time() < t_end and (pub.get_subscription_count() == 0 or 'o' not in s or 'a' not in s):
        rclpy.spin_once(n, timeout_sec=0.1)
    off = s['a'] - s['o']                                  # 지도 yaw = 오도메트리 yaw + off

    def turn_to(deg):
        tgt = math.radians(deg); t0 = time.time()
        while time.time() - t0 < 12:
            rclpy.spin_once(n, timeout_sec=0.03)
            e = wrap(tgt - (s['o'] + off))
            if abs(e) < math.radians(2):
                break
            t = Twist(); t.angular.z = max(-0.35, min(0.35, 1.5 * e)) if abs(e) > math.radians(6) else (0.12 if e > 0 else -0.12)
            pub.publish(t)
        for _ in range(4):
            pub.publish(Twist()); time.sleep(0.03)

    k = int(round(abs(end - start) / step))
    for i in range(k + 1):
        d = start + (step if end > start else -step) * i
        turn_to(d)
        now = math.degrees(wrap(s['o'] + off))
        print(f'{time.strftime("%H:%M:%S")} 방향 목표 {d:+.0f}° 지금 {now:+.1f}° → {hold:.1f}초 멈춤', flush=True)
        t0 = time.time()
        while time.time() - t0 < hold:
            rclpy.spin_once(n, timeout_sec=0.05)
    print('끝', flush=True)


if __name__ == '__main__':
    main()
