"""Optional Pi entry point. Run instead of aruco_node.py."""
import threading
from time import monotonic

import cv2 as cv
import numpy as np
import rclpy
from rcl_interfaces.msg import SetParametersResult
from sensor_msgs.msg import CompressedImage

from aruco_node import ArucoNode, SENSOR, TIMEOUT

TOPIC = '/aruco/monitor/compressed'
OPTIONS = {'monitor_width': (320, 64, 640), 'monitor_height': (240, 48, 480),
           'jpeg_quality': (60, 1, 100), 'monitor_fps': (10, 0, 30)}


def encode(msg, info, results, width, height, quality):
    channels = 1 if msg.encoding == 'mono8' else 3
    rows = np.frombuffer(msg.data, np.uint8).reshape(msg.height, msg.step)
    src = rows[:, :msg.width*channels].reshape(msg.height, msg.width, channels)
    if channels == 1:
        img = cv.cvtColor(src, cv.COLOR_GRAY2BGR)
    elif msg.encoding == 'rgb8':
        img = cv.cvtColor(src, cv.COLOR_RGB2BGR)
    else:
        img = src.copy()
    K = np.array(info.k, float).reshape(3, 3)
    dist = np.array(info.d, float) if len(info.d) else np.zeros(5)
    for i, (corners, pose, filt, _) in results.items():
        if corners is None:
            continue
        pts = np.rint(corners).astype(np.int32)
        color = (40, 235, 95) if filt is not None else (0, 165, 255)
        cv.polylines(img, [pts], True, color, 3)
        x, y = pts.min(axis=0)
        origin = (min(int(x), msg.width-80), max(30, int(y)-7))
        for ink, thickness in [((0, 0, 0), 6), (color, 2)]:
            cv.putText(img, f'ID {i}', origin, cv.FONT_HERSHEY_SIMPLEX, .85,
                       ink, thickness, cv.LINE_AA)
        if filt is not None:
            cv.drawFrameAxes(img, K, dist, *pose[:2], .05, 4)
    small = cv.resize(img, (width, height), interpolation=cv.INTER_AREA)
    ok, jpeg = cv.imencode('.jpg', small, [cv.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError('JPEG encoding failed')
    return CompressedImage(header=msg.header, format='bgr8; jpeg compressed bgr8',
                           data=jpeg.tobytes())


class MonitorNode(ArucoNode):
    def __init__(self):
        super().__init__()
        self.add_on_set_parameters_callback(self.validate)
        for name, (default, _, _) in OPTIONS.items():
            self.declare_parameter(name, default)
        self.video = self.create_publisher(CompressedImage, TOPIC, SENSOR)
        self.ready = threading.Condition()
        self.pending = None
        self.stopping = False
        self.worker = threading.Thread(target=self.run_video, daemon=True)
        self.worker.start()

    @staticmethod
    def validate(params):
        for p in params:
            if p.name in OPTIONS:
                _, lo, hi = OPTIONS[p.name]
                if type(p.value) is not int or not lo <= p.value <= hi:
                    return SetParametersResult(successful=False, reason=f'{p.name}: {lo}..{hi}')
        return SetParametersResult(successful=True)

    def image(self, msg):
        # Parent callbacks run serially. Retain the exact image only until handoff.
        self.current = msg
        try:
            super().image(msg)
        finally:
            self.current = None

    def publish_result(self, header, results=None, error=''):
        super().publish_result(header, results, error)
        with self.ready:
            self.pending = ((self.current, self.info, results, monotonic())
                            if results is not None else None)
            self.ready.notify()

    def run_video(self):
        last = float('-inf')
        while True:
            with self.ready:
                self.ready.wait_for(lambda: self.stopping or self.pending is not None)
                if self.stopping:
                    return
                fps = self.get_parameter('monitor_fps').value
                if not fps:
                    self.pending = None
                    continue
                delay = last + 1/fps - monotonic()
                if delay > 0:
                    self.ready.wait(delay)
                    continue
                msg, info, results, arrived = self.pending
                self.pending = None
            try:
                if not self.video.get_subscription_count() or monotonic()-arrived > TIMEOUT:
                    continue
                last = monotonic()
                settings = [self.get_parameter(k).value for k in
                            ('monitor_width', 'monitor_height', 'jpeg_quality')]
                packet = encode(msg, info, results, *settings)
                if monotonic()-arrived <= TIMEOUT and self.get_parameter('monitor_fps').value:
                    self.video.publish(packet)
            except Exception as exc:
                if rclpy.ok():
                    self.get_logger().warning(f'Monitor frame skipped: {exc}', throttle_duration_sec=5)

    def destroy_node(self):
        with self.ready:
            self.stopping = True
            self.ready.notify()
        self.worker.join()
        return super().destroy_node()


if __name__ == '__main__':
    rclpy.init()
    node = MonitorNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
