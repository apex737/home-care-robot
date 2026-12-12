"""로봇 코어 노드: mode 관리 + 순찰 + heartbeat 리포터 (Step 3).

Step 5 의 응급 상태기계·판단 정책, Step 6·7 의 events/captures 전송도 이 노드에 붙인다.
한 노드에 모으는 이유: heartbeat 에 넣을 값(mode, nav_state, pose, room, event_id, command_result)이
모두 여기서 결정되므로, 노드를 나누면 그 값들을 토픽으로 주고받는 동기화 문제가 생긴다.

    ros2 launch tb3_core robot.launch.py                    # config/robot.yaml 사용
    ros2 launch tb3_core robot.launch.py server_url:=http://192.168.0.10:8080

타이머 2개 (둘 다 ROS executor 스레드에서 돎 → 상태 변수에 락이 필요 없음)
  - 0.2초 tick: 순찰 진행, 서버 응답(명령) 처리
  - heartbeat_period(벽시계): heartbeat 만들어 전송 스레드에 맡김 (기다리지 않음)
"""
import json
import math
import os
import time

import rclpy
from ament_index_python.packages import get_package_share_directory
from rclpy.clock import Clock, ClockType
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import BatteryState, CameraInfo, CompressedImage, Image
from std_msgs.msg import String

from tb3_core.heartbeat import CommandTracker, HeartbeatBuilder, person_unavailable
from tb3_core.http_sender import HeartbeatSender
from tb3_core.patrol import Patrol
from tb3_nav.go_to import GoTo
from tb3_nav.rooms import RoomMap

CAMERA_TYPES = {'camera_info': CameraInfo, 'compressed': CompressedImage, 'raw': Image}


class RobotNode(Node):
    def __init__(self):
        super().__init__('tb3_robot')
        home = get_package_share_directory('tb3_home')
        p = self.declare_parameter
        p('robot_id', 'tb3-01')
        p('map_id', 'home-01')
        p('timezone', 'Asia/Seoul')
        p('server_url', 'http://127.0.0.1:8080')
        p('token', 'dev-token')               # 환경변수 TB3_SERVER_TOKEN 이 있으면 그쪽 우선
        p('heartbeat_period', 1.0)
        p('http_timeout', 1.0)
        p('rooms_file', os.path.join(home, 'maps', 'home-01_rooms.yaml'))
        p('patrol_rooms', ['living', 'bedroom'])
        p('dwell_sec', 5.0)
        p('retry_wait_sec', 3.0)
        p('go_to_timeout', 90.0)
        p('autostart_patrol', True)
        p('battery_topic', '/battery_state')
        p('battery_empty_v', 11.0)            # percentage 가 없을 때 전압 환산: 3S LiPo 11.1V 기준
        p('battery_full_v', 12.6)
        p('camera_topic', '/camera/camera_info')
        p('camera_msg_type', 'camera_info')   # camera_info / compressed / raw
        p('camera_stale_sec', 3.0)
        p('person_topic', '/person_observation')   # tb3_vision 출력 (JSON)
        p('person_stale_sec', 2.0)                 # 이보다 오래된 관찰이면 unavailable
        g = lambda name: self.get_parameter(name).value   # noqa: E731

        self.rooms = RoomMap.load(g('rooms_file'))
        self.nav = GoTo(self, self.rooms, timeout_sec=g('go_to_timeout'))
        self.patrol = Patrol(self.nav, g('patrol_rooms'), dwell_sec=g('dwell_sec'),
                             retry_wait_sec=g('retry_wait_sec'), logger=self.get_logger().info)
        self.mode = 'idle'
        self.event_id = None      # Step 5: 응급 시작 시 발급

        self.hb = HeartbeatBuilder(g('robot_id'), g('map_id'), tz=g('timezone'))
        self.cmds = CommandTracker(handlers={}, tz=g('timezone'), logger=self.get_logger().info)
        token = os.environ.get('TB3_SERVER_TOKEN', g('token'))
        url = g('server_url').rstrip('/') + '/api/robot/heartbeat'
        self.sender = HeartbeatSender(url, token, timeout_sec=g('http_timeout'), logger=self._log_level)

        self.battery = None
        self.batt_empty_v = g('battery_empty_v')
        self.batt_full_v = g('battery_full_v')
        self.create_subscription(BatteryState, g('battery_topic'), self._on_battery, 10)
        self.camera_stale_sec = g('camera_stale_sec')
        self._camera_last = None
        self.create_subscription(CAMERA_TYPES[g('camera_msg_type')], g('camera_topic'),
                                 self._on_camera, qos_profile_sensor_data)

        self.person_obs = None           # 비전 노드의 마지막 관찰 (dict)
        self._person_mono = None
        self.person_stale_sec = g('person_stale_sec')
        self.create_subscription(String, g('person_topic'), self._on_person, 10)

        self.create_timer(0.2, self._tick)
        # heartbeat 는 '벽시계' 기준 주기여야 한다(서버가 수신 시각으로 10초/30초 판정).
        # use_sim_time 이면 기본 타이머는 Gazebo 시계를 따라가 실시간보다 느려질 수 있어 STEADY 시계로 돌린다
        self.create_timer(g('heartbeat_period'), self._send_heartbeat,
                          clock=Clock(clock_type=ClockType.STEADY_TIME))
        self._autostart = g('autostart_patrol')
        self._started_mono = time.monotonic()
        self.get_logger().info(f'boot_id={self.hb.boot_id} → {url} (주기 {g("heartbeat_period")}s)')

    # ------------------------------------------------------------------ 입력
    def _on_battery(self, msg):
        """실물: turtlebot3_node 가 OpenCR 보드에서 잰 배터리 전압으로 /battery_state 발행 (Pi 에 ADC 불필요).
        percentage 가 유효하면 그대로, 비어 있으면(NaN·0) 전압을 3S LiPo 범위로 선형 환산한다."""
        pct = msg.percentage
        if not math.isnan(pct) and pct > 0.0:
            self.battery = pct / 100.0 if pct > 1.0 else pct     # 드라이버에 따라 0~100 으로 오는 경우 대비
        elif msg.voltage > 0.0:
            # 전압-잔량은 실제로는 비선형(방전 곡선)이라 대략값. 데모의 '배터리 낮음' 표시 정도로만 쓴다
            self.battery = (msg.voltage - self.batt_empty_v) / (self.batt_full_v - self.batt_empty_v)

    def _on_camera(self, _msg):
        self._camera_last = time.monotonic()

    def _on_person(self, msg):
        try:
            self.person_obs = json.loads(msg.data)
            self._person_mono = time.monotonic()
        except ValueError:
            self.get_logger().warning('person_observation JSON 해석 실패', throttle_duration_sec=10.0)

    def _person(self):
        """heartbeat person 필드. 비전 노드가 없거나 관찰이 오래됐으면 관찰 불가(detected=null).
        person.room 은 로봇 카메라로 본 사람이므로 '로봇이 있는 방'으로 근사한다(깊이 없는 RGB 라 거리 미상)."""
        o = self.person_obs
        if o is None or time.monotonic() - self._person_mono > self.person_stale_sec:
            return person_unavailable()
        pose = self.nav.pose()
        return {'detected': o.get('detected'),
                'confidence': o.get('confidence'),
                'room': (self.rooms.room_of(pose[0], pose[1]) if pose else None) if o.get('detected') else None,
                'posture': o.get('posture', 'unknown'),
                'activity': o.get('activity', 'unknown'),
                'observation_quality': o.get('observation_quality', 'unavailable'),
                'observed_at': o.get('observed_at')}

    def _log_level(self, level, msg):
        # rclpy: 같은 코드 줄에서 로그 수준을 바꾸면 ValueError → 줄을 나눔 (Step 2 에서 겪은 문제)
        if level == 'warn':
            self.get_logger().warning(msg)
        else:
            self.get_logger().info(msg)

    # ------------------------------------------------------------------ 주기 작업
    def _tick(self):
        nav_ok = self.nav._client.server_is_ready()
        if self.mode in ('idle', 'error') and self._autostart and nav_ok and self.nav.pose() is not None:
            self.mode = 'patrol'
            self.patrol.resume()
        if self.mode == 'patrol' and not nav_ok:
            self.get_logger().error('NAV2 액션 서버 없음 → mode=error, 순찰 중단')
            self.patrol.stop()
            self.mode = 'error'
        if self.mode == 'patrol':
            self.patrol.tick()
        for seq, code, data in self.sender.poll():
            if code == 200 and data is not None:
                self.cmds.on_response(data)

    def _modules(self):
        cam = 'unknown'
        if self._camera_last is not None:
            cam = 'ok' if time.monotonic() - self._camera_last < self.camera_stale_sec else 'error'
        return {'camera': cam,
                'navigation': 'ok' if self.nav._client.server_is_ready() else 'error',
                'pose_detection': self._pose_detection_state(),
                'microphone': 'unknown', 'speaker': 'unknown'}

    def _pose_detection_state(self):
        if self._person_mono is None:
            return 'unknown'
        fresh = time.monotonic() - self._person_mono < self.person_stale_sec
        return 'ok' if fresh and self.person_obs.get('observation_quality') != 'unavailable' else 'error'

    def _send_heartbeat(self):
        pose = self.nav.pose()
        body = self.hb.build(
            mode=self.mode, pose=pose, room=self.rooms.room_of(pose[0], pose[1]) if pose else None,
            nav_state=self.nav.state, battery=self.battery, person=self._person(), modules=self._modules(),
            event_id=self.event_id, command_result=self.cmds.result_to_report())
        self.sender.submit(body)
        if body['seq'] % 30 == 0:
            s, ps = self.sender.stats, self.patrol.stats
            self.get_logger().info(
                f'hb seq={body["seq"]} 전송 ok {s["ok"]} 실패 {s["fail"]} 버림 {s["dropped"]} | '
                f'mode={self.mode} {self.nav.state} room={body["room"]} | 순찰 도착 {ps["arrived"]} '
                f'실패 {ps["failed"]} {ps["laps"]}바퀴')

    def destroy_node(self):
        self.sender.close()
        super().destroy_node()


def main():
    rclpy.init()
    node = RobotNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.patrol.stop()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
