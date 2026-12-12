"""Gazebo에 home_01 월드를 띄우고 TurtleBot3 Waffle을 (0,0)에 스폰한다.

    ros2 launch tb3_home sim_home.launch.py            # Gazebo 창 포함
    ros2 launch tb3_home sim_home.launch.py gui:=false # 서버만 (가볍게)

TURTLEBOT3_MODEL 환경변수(waffle)를 turtlebot3_gazebo 쪽 launch가 읽는다.
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, SetEnvironmentVariable
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    pkg_home = get_package_share_directory('tb3_home')
    pkg_gazebo_ros = get_package_share_directory('gazebo_ros')
    tb3_gazebo = get_package_share_directory('turtlebot3_gazebo')
    tb3_launch = os.path.join(tb3_gazebo, 'launch')
    model = os.environ.get('TURTLEBOT3_MODEL', 'waffle')
    robot_sdf = os.path.join(tb3_gazebo, 'models', f'turtlebot3_{model}', 'model.sdf')

    world = os.path.join(pkg_home, 'worlds', 'home_01.world')
    gui = LaunchConfiguration('gui')
    use_sim_time = LaunchConfiguration('use_sim_time', default='true')

    return LaunchDescription([
        # 실물과 같은 모델로 고정 (셸에서 깜빡해도 안전하게)
        SetEnvironmentVariable('TURTLEBOT3_MODEL', model),
        # 온라인 모델 DB 조회 끄기 (WSL 등에서 시작이 수십 초~무한 대기하는 원인)
        SetEnvironmentVariable('GAZEBO_MODEL_DATABASE_URI', ''),
        DeclareLaunchArgument('gui', default_value='true'),
        DeclareLaunchArgument('x_pose', default_value='0.0'),
        DeclareLaunchArgument('y_pose', default_value='0.0'),

        # 물리 시뮬레이션 서버 (/clock 발행 → use_sim_time 기준 시계)
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(os.path.join(pkg_gazebo_ros, 'launch', 'gzserver.launch.py')),
            launch_arguments={'world': world}.items()),
        # 3D 화면 (선택)
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(os.path.join(pkg_gazebo_ros, 'launch', 'gzclient.launch.py')),
            condition=IfCondition(gui)),
        # URDF → /tf_static (base_footprint → base_scan 등 센서 위치)
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(os.path.join(tb3_launch, 'robot_state_publisher.launch.py')),
            launch_arguments={'use_sim_time': use_sim_time}.items()),
        # 로봇 스폰 (Gazebo 플러그인이 /scan, /odom, /tf(odom→base_footprint), /cmd_vel 을 제공)
        # turtlebot3 기본 spawn launch 는 /spawn_entity 를 30초만 기다리는데, gzserver 가 늦게 뜨면
        # (WSL·디스크 캐시 상태에 따라 30초 넘게 걸리기도 함) 로봇 없이 시뮬이 도는 일이 있어 120초로 늘림
        Node(package='gazebo_ros', executable='spawn_entity.py', output='screen',
             arguments=['-entity', model, '-file', robot_sdf, '-timeout', '120',
                        '-x', LaunchConfiguration('x_pose'), '-y', LaunchConfiguration('y_pose'), '-z', '0.01']),
    ])
