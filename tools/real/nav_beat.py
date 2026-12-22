#!/usr/bin/env python3
"""노트북 생존 신호 /nav_beat (10Hz). Pi 의 nav_guard.py 가 이게 0.6초 끊기거나 늦으면 로봇을 멈춤."""
import rclpy
from std_msgs.msg import Header

rclpy.init()
n = rclpy.create_node('nav_beat')
pub = n.create_publisher(Header, '/nav_beat', 1)
n.create_timer(0.1, lambda: pub.publish(Header(stamp=n.get_clock().now().to_msg())))
try:
    rclpy.spin(n)
except KeyboardInterrupt:
    pass
