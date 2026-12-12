"""로봇 코어 노드 실행 (순찰 + heartbeat).

    ros2 launch tb3_core robot.launch.py                                   # config/robot.yaml 그대로
    ros2 launch tb3_core robot.launch.py server_url:=http://192.168.0.10:8080 use_sim_time:=false
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def _node(context):
    cfg = os.path.join(get_package_share_directory('tb3_core'), 'config', 'robot.yaml')
    over = {'use_sim_time': LaunchConfiguration('use_sim_time').perform(context) == 'true'}
    url = LaunchConfiguration('server_url').perform(context)
    if url:                       # 인자를 준 경우에만 robot.yaml 값을 덮어씀
        over['server_url'] = url
    return [Node(package='tb3_core', executable='robot_node', name='tb3_robot', output='screen',
                 parameters=[cfg, over])]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('use_sim_time', default_value='true'),
        DeclareLaunchArgument('server_url', default_value=''),
        OpaqueFunction(function=_node),
    ])
