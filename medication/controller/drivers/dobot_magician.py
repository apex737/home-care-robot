"""Dobot Magician USB 직렬 통신 (pyserial만 사용).

팀원 코드 ~/Projects/dobot/01_협업_중앙서버/soARM_Dobot_협업_작업저장소/dobot_usb.py,
robot_control/dobot/protocol.py 의 패킷·응답 처리와 안전 원칙을 그대로 옮기고 필요한 명령을 더했다.
  - 프로토콜: Dobot Communication Protocol V1.1.5 (패킷 AA AA len id ctrl params checksum)
  - 응답이 없으면 같은 명령을 다시 보내지 않는다 (faulted → 다시 연결해야 함). stop만 예외.
  - 알람이 있으면 움직이지 않고, 알람을 자동으로 지우지 않는다.
  - stop()은 큐 실행 정지 + 큐 비우기. 흡착은 끄지 않는다 (들고 있는 약이 떨어지지 않게).

좌표: Dobot 컨트롤러 좌표 (mm, 도). r은 끝단 회전.
"""
from __future__ import annotations

import math
import struct
import threading
import time

# Dobot 공식 사양 관절 범위 J1 ±120°, J2 -5~90°, J3 -15~90°, J4 ±140° 에서 끝 2~5°를 뺀 값 (J1~J4, 도).
# (팀원 코드는 더 좁은 (-89,89),(-4,84),(-9,89),(-89,89)를 썼음.) devices.yaml dobot.joint_limits로 바꿀 수 있음.
DEFAULT_JOINT_LIMITS = ((-115, 115), (-3, 88), (-13, 88), (-135, 135))
L_REAR, L_FORE = 135.0, 147.0     # 뒷팔·앞팔 길이 (mm)

MODE_JUMP, MODE_MOVJ, MODE_MOVL = 0, 1, 2


class DobotError(RuntimeError):
    pass


class Stopped(DobotError):
    pass


def packet(command, control=0, params=b""):
    payload = bytes((command, control)) + params
    if len(payload) > 255:
        raise ValueError("Packet too long")
    return b"\xaa\xaa" + bytes((len(payload),)) + payload + bytes((-sum(payload) & 255,))


def joint_angles(x, y, z, r, tcp_x, joint_limits=DEFAULT_JOINT_LIMITS):
    """목표 좌표의 관절각 추정 + 범위 검사 (팀원 validate_path와 같은 식). 범위 밖이면 DobotError."""
    radius = math.hypot(x, y)
    if radius < 1:
        raise DobotError("목표가 베이스 중심")
    reach = radius - tcp_x
    cosine = (reach ** 2 + z ** 2 - L_REAR ** 2 - L_FORE ** 2) / (2 * L_REAR * L_FORE)
    if not -1 <= cosine <= 1:
        raise DobotError(f"팔이 닿지 않는 거리: ({x:.0f},{y:.0f},{z:.0f})")
    elbow = math.acos(cosine)
    alpha = math.atan2(z, reach) + math.atan2(L_FORE * math.sin(elbow), L_REAR + L_FORE * math.cos(elbow))
    base = math.degrees(math.atan2(y, x))
    joints = (base, 90 - math.degrees(alpha), math.degrees(elbow - alpha), r - base)
    for axis, (a, (lo, hi)) in enumerate(zip(joints, joint_limits), 1):
        if not lo <= a <= hi:
            raise DobotError(f"J{axis}={a:.1f}° 가 범위 [{lo}, {hi}] 밖: ({x:.0f},{y:.0f},{z:.0f},{r:.0f})")
    return joints


class Magician:
    def __init__(self, port, *, joint_limits=DEFAULT_JOINT_LIMITS, workspace=None):
        import serial
        self.serial = serial.Serial(port, 115200, timeout=0.05, write_timeout=1.5, exclusive=True)
        self.port = port
        self.lock = threading.RLock()
        self.buffer = bytearray()
        self.faulted = False
        self.stop_event = threading.Event()
        self.joint_limits = joint_limits
        self.workspace = workspace         # {"min": [x,y,z], "max": [x,y,z]}
        self.suction_on = False

    # ------------------------------------------------------------------ 통신
    def request(self, command, control=0, params=b"", length=0, *, emergency=False):
        with self.lock:
            if self.faulted and not emergency:
                raise DobotError("직렬 통신 상태 불확실 — 확인 후 다시 연결")
            try:
                data = packet(command, control, params)
                if self.serial.write(data) != len(data):
                    raise DobotError("직렬 쓰기 불완전")
                deadline = time.monotonic() + 1.5
                while time.monotonic() < deadline:
                    self.buffer.extend(self.serial.read(max(1, self.serial.in_waiting)))
                    while True:
                        pos = self.buffer.find(b"\xaa\xaa")
                        if pos < 0:
                            self.buffer[:] = self.buffer[-1:] if self.buffer[-1:] == b"\xaa" else b""
                            break
                        del self.buffer[:pos]
                        if len(self.buffer) < 3:
                            break
                        size = self.buffer[2]
                        if size < 2:
                            del self.buffer[0]
                            continue
                        if len(self.buffer) < size + 4:
                            break
                        body = bytes(self.buffer[3:3 + size])
                        checksum = self.buffer[3 + size]
                        if (sum(body) + checksum) & 255:
                            del self.buffer[0]
                            continue
                        del self.buffer[:size + 4]
                        if body[0] == command:
                            if length is not None and len(body[2:]) != length:
                                raise DobotError(f"명령 {command} 응답 길이 {len(body[2:])} (기대 {length})")
                            return body[2:]
                raise DobotError(f"명령 {command} 응답 없음 — 다시 보내지 않음")
            except BaseException:
                if not emergency:
                    self.faulted = True
                raise

    # ------------------------------------------------------------------ 읽기
    def pose(self):
        v = struct.unpack("<8f", self.request(10, length=32))
        if not all(math.isfinite(x) for x in v):
            raise DobotError("좌표 값 이상")
        return v[:4]                     # x, y, z, r

    def joints(self):
        return struct.unpack("<8f", self.request(10, length=32))[4:]

    def alarms(self):
        bits = self.request(20, length=16)
        return [i for i in range(128) if bits[i // 8] & (1 << (i % 8))]

    def clear_alarms(self):
        """알람 해제 (명령 20 쓰기). 사람이 원인을 확인한 뒤에만 부른다 — 제어기는 자동으로 부르지 않음."""
        self.request(20, 1)
        return self.alarms()

    def tcp(self):
        return struct.unpack("<3f", self.request(60, length=12))

    def suction_state(self):
        enabled, on = struct.unpack("<2B", self.request(62, length=2))
        return bool(enabled and on)

    def queued_index(self):
        return struct.unpack("<Q", self.request(246, length=8))[0]

    # ------------------------------------------------------------------ 설정
    def set_speed(self, lin_v, lin_a, joint_v, joint_a):
        self.request(80, 1, struct.pack("<8f", *([joint_v] * 4), *([joint_a] * 4)))
        self.request(81, 1, struct.pack("<4f", lin_v, 50.0, lin_a, 50.0))
        self.request(83, 1, struct.pack("<2f", 100.0, 100.0))

    # ------------------------------------------------------------------ 동작
    def stop(self):
        """큐 실행 정지 + 비우기. 흡착은 유지. 다른 스레드에서 불러도 됨."""
        self.stop_event.set()
        try:
            self.request(242, 1, emergency=True)
            self.request(245, 1, emergency=True)
        except Exception:  # noqa: BLE001
            pass

    def _start_queue(self):
        al = self.alarms()
        if al:
            raise DobotError(f"Dobot 알람 {al} — 자동으로 지우지 않음. DobotStudio 등으로 원인 확인 후 해제")
        self.request(242, 1)
        self.request(245, 1)
        self.request(240, 1)

    def check_target(self, x, y, z, r):
        if self.workspace:
            lo, hi = self.workspace["min"], self.workspace["max"]
            if not all(lo[k] <= v <= hi[k] for k, v in enumerate((x, y, z))):
                raise DobotError(f"작업 공간 밖 목표 ({x:.0f},{y:.0f},{z:.0f}) — workspace_mm {lo}~{hi}")
        joint_angles(x, y, z, r, self.tcp()[0], self.joint_limits)

    def move(self, target, mode=MODE_MOVJ, timeout=30.0):
        """target=(x,y,z,r). MOVJ(관절 보간) 또는 MOVL(직선). 도착할 때까지 블록."""
        x, y, z, r = (float(v) for v in target)
        self.check_target(x, y, z, r)
        if mode == MODE_MOVL:            # 직선 경로 중간도 범위 안인지
            sx, sy, sz, sr = self.pose()
            n = max(1, int(math.dist((sx, sy, sz), (x, y, z)) / 5))
            for k in range(1, n):
                f = k / n
                self.check_target(sx + (x - sx) * f, sy + (y - sy) * f, sz + (z - sz) * f, sr + (r - sr) * f)
        if self.stop_event.is_set():
            raise Stopped("stop() 요청됨")
        self._start_queue()
        index = struct.unpack("<Q", self.request(84, 3, struct.pack("<B4f", mode, x, y, z, r), length=8))[0]
        return self._wait(index, (x, y, z, r), timeout)

    def _wait(self, index, target, timeout):
        deadline = time.monotonic() + timeout
        settled = 0
        while time.monotonic() < deadline:
            if self.stop_event.is_set():
                raise Stopped("stop() 요청 — 이동 중단")
            al = self.alarms()
            if al:
                self.stop()
                raise DobotError(f"이동 중 알람 {al}")
            actual = self.pose()
            close = math.dist(actual[:3], target[:3]) <= 1.5 and abs((actual[3] - target[3] + 180) % 360 - 180) <= 1.5
            settled = settled + 1 if (self.queued_index() >= index and close) else 0
            if settled >= 2:
                return actual
            time.sleep(0.08)
        self.stop()
        raise DobotError(f"이동 시간 초과 {timeout:.0f}s — 목표 {tuple(round(v, 1) for v in target)}")

    def suction(self, on):
        """흡착컵 (명령 62). ON=(제어1, 흡입1). OFF는 팀원 ROS2 드라이버와 같이 (0, 0) = 펌프 끔."""
        if on:
            self.suction_on = True        # 응답을 못 받아도 '켜졌을 수 있음'으로 취급
        self.request(62, 1, bytes((1, 1)) if on else bytes((0, 0)))
        if self.suction_state() != bool(on):
            raise DobotError("흡착 명령 확인 불일치")
        self.suction_on = bool(on)

    def gripper_state(self):
        enabled, grip = struct.unpack("<2B", self.request(63, length=2))
        return bool(enabled), bool(grip)

    def gripper(self, mode):
        """공압 집게 (명령 63). mode: "close"=(1,1) 쥐기, "open"=(1,0) 벌리기, "off"=(0,0) 펌프 끔."""
        params = {"close": (1, 1), "open": (1, 0), "off": (0, 0)}[mode]
        if mode == "close":
            self.suction_on = True        # '들고 있음' 표시 (stop이 놓지 않게)
        self.request(63, 1, bytes(params))
        if mode != "close":
            self.suction_on = False

    def firmware_home(self, timeout=120):
        """실제 하드웨어 호밍 (명령 31). 리밋에 닿으며 움직이므로 주변을 비우고 실행."""
        target = struct.unpack("<4f", self.request(30, length=16))
        self._start_queue()
        index = struct.unpack("<Q", self.request(31, 3, struct.pack("<I", 0), length=8))[0]
        return self._wait(index, target, timeout)

    def close(self):
        try:
            self.serial.close()
        except Exception:  # noqa: BLE001
            pass
