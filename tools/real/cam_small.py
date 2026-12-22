#!/usr/bin/env python3
"""Pi 안에서 도는 카메라 재압축기: 리얼센스 원본(/camera/camera/color/image_raw, Pi 안에서만 오감) → JPEG 품질 Q → /camera/small/compressed.

리얼센스 노드의 compressed 는 품질 95 고정(실행 중 jpeg_quality 를 바꿔도 안 바뀜)이라 침실 장면에서 한 장 124KB, 6장/초 ≈ 6Mbps.
붐비는 2.4GHz 교실 Wi-Fi 에서 노트북 응답이 1~2.6초로 밀려 안전 중계기가 멈춤 (12/22).
    python3 cam_small.py [품질=60] [최대 fps=6]
"""
import sys
import time

import cv2
import numpy as np
import rclpy
from rclpy.qos import QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from sensor_msgs.msg import CompressedImage, Image

Q = int(sys.argv[1]) if len(sys.argv) > 1 else 60
FPS = float(sys.argv[2]) if len(sys.argv) > 2 else 6.0


def main():
    rclpy.init(); n = rclpy.create_node('cam_small')
    # reliable 로 내야 reliable(비전 노드·기본 QoS)·best-effort 구독 둘 다 받는다. depth 1: 밀리면 옛 장은 버림
    pub = n.create_publisher(CompressedImage, '/camera/small/compressed', QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE))
    st = {'last': 0.0, 'n': 0, 'bytes': 0, 't0': time.time()}

    def cb(m):
        now = time.time()
        if now - st['last'] < 1.0 / FPS - 0.01 or pub.get_subscription_count() == 0:
            return
        st['last'] = now
        a = np.frombuffer(m.data, np.uint8).reshape(m.height, m.step)[:, :m.width * 3].reshape(m.height, m.width, 3)
        if m.encoding.lower() == 'rgb8':
            a = cv2.cvtColor(a, cv2.COLOR_RGB2BGR)
        ok, j = cv2.imencode('.jpg', a, [cv2.IMWRITE_JPEG_QUALITY, Q])
        if not ok:
            return
        o = CompressedImage(); o.header = m.header; o.format = 'jpeg'; o.data = j.tobytes(); pub.publish(o)
        st['n'] += 1; st['bytes'] += len(o.data)
        if now - st['t0'] >= 10:
            print(f'{st["n"] / (now - st["t0"]):.1f}장/초, 한 장 {st["bytes"] / max(st["n"], 1) / 1000:.0f}KB', flush=True)
            st.update(n=0, bytes=0, t0=now)

    n.create_subscription(Image, '/camera/camera/color/image_raw', cb, qos_profile_sensor_data)
    print(f'재압축 시작: 품질 {Q}, 최대 {FPS}장/초 → /camera/small/compressed', flush=True)
    rclpy.spin(n)


if __name__ == '__main__':
    main()
