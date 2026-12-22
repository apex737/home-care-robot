#!/usr/bin/env python3
"""Pi 안에서 도는 배터리·모터 감시 (Wi-Fi 가 끊겨도 동작).

- /battery_state 를 1초마다 ~/batt_log/<날짜>.csv 에 남김 (시각, 전압, 최근 5초 중앙값)
- 최근 5초 중앙값이 LIMIT(기본 10.8V, 셀당 3.6V) 아래면 정지, WARN(11.0V) 아래면 경고만
- ~/bringup.log 에 모터 보드 오류(no status packet / stack smashing / process has died)가 새로 나오면 정지
- 정지 = /tmp/nav_stop 을 만들고(nav_guard.py·dock_test.py 가 보고 멈춤) /cmd_vel 0 을 1초간 보냄.
  /tmp/nav_stop 은 사람이 지워야 풀림 (rm /tmp/nav_stop)
12/22: 11.1V 는 공칭 전압 어림값이었음. 11.03V 에서 모터 보드가 한 번 끊겼지만 원인(저전압/리얼센스 USB 전류)을 못 가렸다.
    python3 batt_watch.py [LIMIT=10.8]
"""
import collections, os, re, statistics, subprocess, sys, time

import rclpy
from geometry_msgs.msg import Twist
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import BatteryState

LIMIT = float(sys.argv[1]) if len(sys.argv) > 1 else 10.8
WARN, STOP, LOG = 11.0, '/tmp/nav_stop', os.path.expanduser('~/bringup.log')
ERR = re.compile(r'no status packet|stack smashing|process has died|\[ERROR\].*(dynamixel|Failed to)', re.I)


def throttled():
    """Pi 전원 상태 (vcgencmd get_throttled): 0x1 지금 전압 부족, 0x10000 부팅 뒤 전압 부족 있었음. 리얼센스 USB 전류 의심 확인용."""
    try:
        return subprocess.run(['vcgencmd', 'get_throttled'], capture_output=True, text=True, timeout=2).stdout.strip().split('=')[-1]
    except Exception:
        return '?'


def usb_events(since):
    """커널 기록의 USB 끊김·과전류·OpenCR(ttyACM) 관련 줄 (권한 없으면 빈 목록)."""
    try:
        out = subprocess.run(['dmesg', '--since', since], capture_output=True, text=True, timeout=2).stdout
    except Exception:
        return []
    return [l for l in out.splitlines() if re.search(r'under-?voltage|over-?current|disconnect|ttyACM|reset .*USB', l, re.I)]


def main():
    rclpy.init(); n = rclpy.create_node('batt_watch')
    pub = n.create_publisher(Twist, '/cmd_vel', 10)
    buf = collections.deque()
    n.create_subscription(BatteryState, '/battery_state', lambda m: buf.append((time.time(), m.voltage)), qos_profile_sensor_data)
    d = os.path.expanduser('~/batt_log'); os.makedirs(d, exist_ok=True)
    out = open(f'{d}/{time.strftime("%Y%m%d")}.csv', 'a'); out.write('# 시작 ' + time.strftime('%H:%M:%S') + f' 한도 {LIMIT}V\n')
    f = open(LOG) if os.path.exists(LOG) else None
    if f: f.seek(0, 2)
    tripped, warned, last, th_last, th = False, False, 0.0, 0.0, throttled()
    print(f'Pi 전원 상태 {th} (0x0 정상, 0x50000/0x50005 = 전압 부족 있었음/지금)', flush=True)
    print(f'감시 시작: 한도 {LIMIT}V (5초 중앙값), 경고 {WARN}V, 모터 오류 → {STOP}', flush=True)

    def trip(why):
        nonlocal tripped
        open(STOP, 'w').write(why + '\n')
        ev = usb_events('-2min')
        out.write(f'# 그때 Pi 전원 상태 {throttled()}, 최근 USB 기록 {len(ev)}줄\n' + ''.join(f'#   {l}\n' for l in ev[-8:]))
        print(time.strftime('%H:%M:%S'), '정지:', why, flush=True); out.write(f'# 정지 {why}\n'); out.flush()
        e = time.time() + 1.0
        while time.time() < e:
            pub.publish(Twist()); time.sleep(0.05)
        tripped = True

    while rclpy.ok():
        rclpy.spin_once(n, timeout_sec=0.2); now = time.time()
        while buf and now - buf[0][0] > 5: buf.popleft()
        if f:
            for line in f.readlines():
                if ERR.search(line) and not tripped:
                    trip('모터/브링업 오류: ' + line.strip()[-120:])
        if now - last >= 1.0 and buf:
            last = now; med = statistics.median(v for _, v in buf)
            if now - th_last >= 5:
                th_last, t2 = now, throttled()
                if t2 != th: print(time.strftime('%H:%M:%S'), f'Pi 전원 상태 {th} → {t2}', flush=True); th = t2
            out.write(f'{time.strftime("%H:%M:%S")},{buf[-1][1]:.3f},{med:.3f},{th}\n'); out.flush()
            if med < LIMIT and not tripped and len(buf) >= 3:
                trip(f'배터리 {med:.2f}V < {LIMIT}V')
            elif med < WARN and not warned:
                warned = True; print(time.strftime('%H:%M:%S'), f'경고: 배터리 {med:.2f}V (한도 {LIMIT}V)', flush=True)
        if tripped and not os.path.exists(STOP):
            tripped = False; print(time.strftime('%H:%M:%S'), '정지 풀림 (사람이 지움)', flush=True)


if __name__ == '__main__':
    main()
