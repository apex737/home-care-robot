#!/usr/bin/env python3
"""리얼센스 압축 영상 화면 (노트북). rqt_image_view 는 .../compressed 를 원본 형식으로 구독해 안 보였음 (12/22).
    python3 tools/real/rs_view.py [토픽=/camera/camera/color/image_raw/compressed]    창에서 q 또는 Esc 로 닫기
"""
import sys
import time

import cv2
import numpy as np
import rclpy
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import CompressedImage

TOPIC = sys.argv[1] if len(sys.argv) > 1 else '/camera/camera/color/image_raw/compressed'


def main():
    rclpy.init()
    n = rclpy.create_node('rs_view')
    box, times = {}, []
    n.create_subscription(CompressedImage, TOPIC, lambda m: box.__setitem__('m', m), qos_profile_sensor_data)
    cv2.namedWindow(TOPIC, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(TOPIC, 800, 600)
    last = None
    while rclpy.ok():
        rclpy.spin_once(n, timeout_sec=0.03)
        m = box.pop('m', None)
        now = time.monotonic()
        if m is not None:
            img = cv2.imdecode(np.frombuffer(m.data, np.uint8), cv2.IMREAD_COLOR)
            if img is not None:
                times = [t for t in times if now - t < 2.0] + [now]
                cv2.putText(img, f'{len(times) / 2.0:.1f} fps  {len(m.data) // 1024} KB', (8, 22),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
                last = (img, now)
                cv2.imshow(TOPIC, img)
        if last is None or now - last[1] > 2.0:
            blank = np.zeros((480, 640, 3), np.uint8) if last is None else last[0].copy()
            cv2.putText(blank, 'no image' if last is None else f'stalled {now - last[1]:.0f}s', (8, 50),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)
            cv2.imshow(TOPIC, blank)
        k = cv2.waitKey(1) & 0xFF
        if k in (ord('q'), 27) or cv2.getWindowProperty(TOPIC, cv2.WND_PROP_VISIBLE) < 1:
            break
    cv2.destroyAllWindows()
    n.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
