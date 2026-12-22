"""Laptop RGB monitor. No camera or tracker dependency."""
from collections import deque
import json
from time import monotonic

import cv2 as cv
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import CompressedImage
from std_msgs.msg import String

WINDOW = 'ArUco | Live monitor'
WHITE, DIM, GREEN, WARN = (246, 241, 230), (194, 179, 161), (148, 236, 96), (70, 174, 255)


class Stream:
    def __init__(self, timeout):
        self.timeout = timeout
        self.times = deque(maxlen=120)
        self.delay = self.stamp = self.data = None

    def push(self, data, stamp, received):
        now = monotonic()
        if not self.live(now):
            self.times.clear()
        self.times.append(now)
        while len(self.times) > 2 and now-self.times[0] > 2:
            self.times.popleft()
        self.data, self.stamp = data, stamp
        self.delay = (received-stamp)/1e6 if stamp else None

    def live(self, now):
        return bool(self.times) and now-self.times[-1] < self.timeout

    def summary(self, now, unit):
        if not self.times:
            return 'WAITING'
        if not self.live(now):
            return f'NO DATA   {now-self.times[-1]:.1f} s'
        span = self.times[-1]-self.times[0]
        rate = f'{(len(self.times)-1)/span:.1f}' if span else '--'
        delay = f'{self.delay:+.0f} ms' if self.delay is not None else '--'
        return f'{rate} {unit}    delay {delay}'


class Monitor(Node):
    def __init__(self):
        super().__init__('aruco_monitor_gui')
        self.video, self.pose = Stream(1.6), Stream(1.)
        qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.create_subscription(CompressedImage, '/aruco/monitor/compressed', self.jpeg, qos)
        self.create_subscription(String, '/aruco/poses', self.measurements, 1)

    def jpeg(self, msg):
        received = self.get_clock().now().nanoseconds
        stamp = msg.header.stamp
        try:
            img = cv.imdecode(np.frombuffer(msg.data, np.uint8), cv.IMREAD_COLOR)
        except cv.error:
            img = None
        self.video.push(img, stamp.sec*10**9+stamp.nanosec, received)

    def measurements(self, msg):
        received = self.get_clock().now().nanoseconds
        data = json.loads(msg.data)
        stamp = data['stamp']
        self.pose.push(data['markers'], stamp['sec']*10**9+stamp['nanosec'], received)


def render(video, pose):
    now = monotonic()
    canvas = np.full((580, 1020, 3), (31, 24, 19), np.uint8)

    def text(s, x, y, color=WHITE, size=.53):
        cv.putText(canvas, s, (x, y), cv.FONT_HERSHEY_SIMPLEX, size, color, 1, cv.LINE_AA)

    for stream, name, unit, x in [(video, 'VIDEO', 'FPS', 14), (pose, 'POSE', 'Hz', 330)]:
        text(name, x, 20, DIM, .44)
        text(stream.summary(now, unit), x, 42, GREEN if stream.live(now) else WARN, .49)
    if video.live(now) and video.data is not None:
        h, w = video.data.shape[:2]
        scale = min(640/w, 480/h)
        w, h = round(w*scale), round(h*scale)
        x, y = (640-w)//2, 50+(480-h)//2
        canvas[y:y+h, x:x+w] = cv.resize(video.data, (w, h))
    else:
        text('JPEG ERROR' if video.live(now) else 'NO VIDEO', 245, 300, WARN, .75)
    text('Q / Esc   Quit', 14, 560, DIM)
    if pose.live(now) and video.live(now):
        text(f'Pose - video stamp   {(pose.stamp-video.stamp)/1e6:+.0f} ms', 280, 560, DIM)

    markers = {m['id']: m for m in pose.data} if pose.live(now) else {}
    for i in range(3):
        top = 3+192*i
        marker = markers.get(i)
        valid = marker and marker['valid']
        status = marker['status'] if marker else 'NO POSE DATA'
        color = GREEN if valid else WARN
        canvas[top:top+188, 640:] = (46, 37, 30)
        canvas[top:top+34, 640:] = (68, 53, 41)
        text(f'Marker ID {i}', 653, top+24, WHITE, .61)
        text(('VALID' if valid else status.upper())[:21], 791, top+24, color)
        if not valid:
            text('No valid measurement', 654, top+108, DIM)
            continue
        text('Camera', 654, top+56, DIM, .46)
        text('Raw', 815, top+56, DIM, .46)
        text('EMA', 918, top+56, DIM, .46)
        for n, label in enumerate(('X (mm)', 'Y (mm)', 'Z (mm)', 'Bearing (deg)', 'Yaw (deg)')):
            text(label, 654, top+80+24*n)
        for key, x, ink in [('raw', 806, WHITE), ('ema', 909, GREEN)]:
            v = marker[key]
            values = [f'{d*1000:+.0f}' for d in v['camera_xyz_m']]
            values.extend([f"{v['bearing_deg']:+.1f}", f"{v['yaw_deg']:+.1f}"])
            for n, value in enumerate(values):
                text(value, x, top+80+24*n, ink)
    return canvas


if __name__ == '__main__':
    rclpy.init()
    node = Monitor()
    try:
        cv.namedWindow(WINDOW, cv.WINDOW_NORMAL | cv.WINDOW_GUI_NORMAL)
        cv.resizeWindow(WINDOW, 1020, 580)
        while rclpy.ok():
            rclpy.spin_once(node, timeout_sec=.02)
            cv.imshow(WINDOW, render(node.video, node.pose))
            if cv.waitKey(1) & 255 in (27, ord('q')) or cv.getWindowProperty(WINDOW, cv.WND_PROP_VISIBLE) < 1:
                break
    except KeyboardInterrupt:
        pass
    finally:
        cv.destroyAllWindows()
        node.destroy_node()
        rclpy.try_shutdown()
