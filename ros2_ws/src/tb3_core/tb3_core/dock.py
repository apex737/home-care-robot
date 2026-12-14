"""독 진입·이탈 판단 모듈 (ROS 무관 순수 파이썬).

NAV2 로 독 앞 목표점(입구 앞 약 0.4m)까지 도착한 뒤부터의 저속 직진 진입(dock)과
직선 후진 이탈(undock)을 판단하는 작은 상태기계다. 정렬은 V자 입구 기구물에 맡기고
회전 명령은 항상 0.0 으로 두며, 정면 라이다 최소 거리와 오도메트리 속도·위치만 사용한다.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable


@dataclass
class DockConfig:
    """독 진입·이탈 판단 설정값."""

    approach_speed: float = 0.04      # 진입 저속 전진 속도 (m/s, 설정 범위 0.03~0.05)
    front_sector_deg: float = 20.0    # 라이다 정면 섹터 전체 각도 (deg, 0° 기준 ±front_sector_deg/2)
    stop_dist: float = 0.18           # 정지 판정 정면 최소 거리 (m, 미만이면 docked 후보)
    stop_confirm: int = 2             # 정지 판정에 필요한 연속 front < stop_dist 프레임 수
    min_forward: float = 0.15         # docked 인정 최소 전진 변위 (m, 시작 위치 대비 미만이면 blocked)
    stall_lin: float = 0.01           # 끼임 판정 오도메트리 직진 속도 기준 (m/s, 미만이면 정지로 간주)
    stall_sec: float = 2.0            # 끼임 판정 지속 시간 (s)
    stall_ok_margin: float = 0.05     # 끼임 시 벽 접촉 docked 인정 여유 거리 (m, stop_dist + stall_ok_margin 안)
    retreat_dist: float = 0.15        # 독 밖 끼임 시 복구 후진 거리 (m, 구간 시작점 대비 직선 거리)
    retreat_speed: float = 0.05       # 복구 후진 및 이탈 후진 속도 크기 (m/s)
    retreat_timeout: float = 6.0      # 복구 후진 제한 시간 (s)
    dock_timeout: float = 25.0        # 전체 진입 제한 시간 (s, start_dock 시점부터)
    max_forward: float = 0.6          # 전진 구간 최대 허용 이동 거리 (m, 넘으면 overshoot)
    undock_dist: float = 0.30         # 이탈 후진 목표 거리 (m, 구간 시작점 대비 직선 거리)
    undock_timeout: float = 10.0      # 이탈 제한 시간 (s)


def _at_least(val: float, target: float) -> bool:
    """부동소수점 반올림 오차를 흡수한 이상(>=) 비교."""
    return val >= target or math.isclose(val, target)


def _at_most(val: float, target: float) -> bool:
    """부동소수점 반올림 오차를 흡수한 이하(<=) 비교."""
    return val <= target or math.isclose(val, target)


def front_min(
    ranges: Iterable[float],
    angle_min: float,
    angle_increment: float,
    sector_deg: float = DockConfig.front_sector_deg,
) -> float | None:
    """라이다 스캔에서 정면(0° ± sector_deg/2) 유효 최소 거리를 반환한다. 유효값이 없으면 None."""
    half = math.radians(sector_deg) / 2.0
    vals = []
    for i, r in enumerate(ranges):
        if r is None or not math.isfinite(r) or r <= 0.0:
            continue
        a = angle_min + i * angle_increment
        d = abs(math.atan2(math.sin(a), math.cos(a)))
        if _at_most(d, half):
            vals.append(r)
    return min(vals) if vals else None


class DockController:
    """독 진입(dock)·이탈(undock) 저속 직선 주행 상태기계.

    state: 'idle' | 'approach' | 'retreat' | 'retry' | 'docked' | 'undocking' | 'undocked' | 'failed'
    reason: failed 사유 — 'stuck' | 'timeout' | 'overshoot' | 'retreat_timeout' | 'blocked' (정상 시 None)
    """

    def __init__(self, cfg: DockConfig | None = None) -> None:
        self.cfg: DockConfig = cfg if cfg is not None else DockConfig()
        self.state: str = 'idle'
        self.reason: str | None = None   # 'stuck' | 'timeout' | 'overshoot' | 'retreat_timeout' | 'blocked'
        self.retries: int = 0
        self._dock_start_t: float | None = None
        self._dock_start_xy: tuple[float, float] | None = None
        self._seg_start_t: float | None = None
        self._seg_start_xy: tuple[float, float] | None = None
        self._stall_since: float | None = None
        self._last_front: float | None = None
        self._stop_hits: int = 0

    @property
    def done(self) -> bool:
        """종료 상태(docked/undocked/failed) 여부."""
        return self.state in ('docked', 'undocked', 'failed')

    def start_dock(self, now: float) -> None:
        """독 앞 도착 시점에서 저속 진입을 시작한다."""
        self.state = 'approach'
        self.reason = None
        self.retries = 0
        self._dock_start_t = now
        self._dock_start_xy = None
        self._seg_start_t = now
        self._seg_start_xy = None
        self._stall_since = None
        self._last_front = None
        self._stop_hits = 0

    def start_undock(self, now: float) -> None:
        """독 안에서 직선 후진 이탈을 시작한다."""
        self.state = 'undocking'
        self.reason = None
        self.retries = 0
        self._dock_start_t = None
        self._dock_start_xy = None
        self._seg_start_t = now
        self._seg_start_xy = None
        self._stall_since = None
        self._last_front = None
        self._stop_hits = 0

    def cancel(self) -> None:
        """진행 중인 진입·이탈을 취소하고 idle 상태로 정지한다."""
        self.state = 'idle'
        self.reason = None
        self._dock_start_t = None
        self._dock_start_xy = None
        self._seg_start_t = None
        self._seg_start_xy = None
        self._stall_since = None
        self._last_front = None
        self._stop_hits = 0

    def step(
        self,
        now: float,
        front: float | None,
        odom_v: float,
        odom_xy: tuple[float, float],
    ) -> tuple[float, float]:
        """한 주기 판단을 수행하고 (linear.x, angular.z) 명령을 반환한다."""
        if self.state == 'idle' or self.done:
            return (0.0, 0.0)

        c = self.cfg
        xy = (float(odom_xy[0]), float(odom_xy[1]))
        if self._dock_start_xy is None and self.state != 'undocking':
            self._dock_start_xy = xy
        if self._seg_start_xy is None:
            self._seg_start_xy = xy
        dist = math.hypot(xy[0] - self._seg_start_xy[0], xy[1] - self._seg_start_xy[1])

        if self.state in ('approach', 'retry'):
            if front is not None:
                self._last_front = front
            if front is not None and front < c.stop_dist:
                self._stop_hits += 1
                if self._stop_hits >= c.stop_confirm:
                    return self._finish_dock(xy)
            else:
                self._stop_hits = 0
            if self._dock_start_t is not None and _at_least(now - self._dock_start_t, c.dock_timeout):
                return self._fail('timeout')
            if dist > c.max_forward:
                return self._fail('overshoot')
            if self._stalled(now, odom_v):
                wall_front = front if front is not None else self._last_front
                if wall_front is not None and _at_most(wall_front, c.stop_dist + c.stall_ok_margin):
                    return self._finish_dock(xy)
                if self.state == 'approach':
                    self._enter_segment('retreat', now, xy)
                    return (-c.retreat_speed, 0.0)
                return self._fail('stuck')
            return (c.approach_speed, 0.0)

        if self.state == 'retreat':
            if self._dock_start_t is not None and _at_least(now - self._dock_start_t, c.dock_timeout):
                return self._fail('timeout')
            if _at_least(dist, c.retreat_dist):
                self.retries += 1
                self._enter_segment('retry', now, xy)
                return (c.approach_speed, 0.0)
            if self._seg_start_t is not None and _at_least(now - self._seg_start_t, c.retreat_timeout):
                return self._fail('retreat_timeout')
            return (-c.retreat_speed, 0.0)

        if self.state == 'undocking':
            if _at_least(dist, c.undock_dist):
                self.state = 'undocked'
                self._stall_since = None
                return (0.0, 0.0)
            if self._seg_start_t is not None and _at_least(now - self._seg_start_t, c.undock_timeout):
                return self._fail('timeout')
            if self._stalled(now, odom_v):
                return self._fail('stuck')
            return (-c.retreat_speed, 0.0)

        return (0.0, 0.0)

    def _stalled(self, now: float, odom_v: float) -> bool:
        """이동 명령 중 오도메트리 직진 속도가 stall_lin 미만인 채 stall_sec 이상 지속됐는지 확인한다."""
        if abs(odom_v) < self.cfg.stall_lin:
            if self._stall_since is None:
                self._stall_since = now
            return _at_least(now - self._stall_since, self.cfg.stall_sec)
        self._stall_since = None
        return False

    def _enter_segment(self, state: str, now: float, xy: tuple[float, float]) -> None:
        """새 주행 구간(retreat/retry)으로 전환하고 구간 기준점과 카운터를 초기화한다."""
        self.state = state
        self._seg_start_t = now
        self._seg_start_xy = xy
        self._stall_since = None
        self._stop_hits = 0

    def _finish_dock(self, xy: tuple[float, float]) -> tuple[float, float]:
        """진입 완료 조건 충족 시 시작 위치 대비 min_forward 이상 전진했는지 확인해 docked 또는 blocked 로 끝낸다."""
        if self._dock_start_xy is not None:
            dock_disp = math.hypot(
                xy[0] - self._dock_start_xy[0],
                xy[1] - self._dock_start_xy[1],
            )
            if not _at_least(dock_disp, self.cfg.min_forward):
                return self._fail('blocked')
        self.state = 'docked'
        self._stall_since = None
        self._stop_hits = 0
        return (0.0, 0.0)

    def _fail(self, reason: str) -> tuple[float, float]:
        """실패 상태로 전환하고 정지 명령을 반환한다."""
        self.state = 'failed'
        self.reason = reason
        self._stall_since = None
        self._stop_hits = 0
        return (0.0, 0.0)
