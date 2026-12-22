"""벽면 밀착 (slow_dist·touch_tol·push_tol·limit_margin, 12/22 리얼센스가 블록 벽을 밀고 지나간 뒤 추가)."""
import random

from tb3_core.dock import DockConfig, DockController

TOUCH = dict(stop_dist=0.17, slow_dist=0.06, slow_speed=0.015, touch_tol=0.006, push_tol=0.03, limit_margin=0.03)


def run(cfg, start=0.60, contact=0.197, wall='light', noise=0.0, dt=0.05, seed=1):
    """정면 라이다 거리 start 에서 출발. 라이다가 contact 일 때 앞이 벽에 닿음.
    wall: light(같이 밀림) / hard(바퀴가 멈춤) / none(닿지 않음). 라이다는 10Hz (두 tick 마다 새 값)."""
    rnd = random.Random(seed)
    c = DockController(DockConfig(**cfg))
    c.start_dock(0.0)
    s, wall_x, v_odom, t, f = 0.0, start, 0.0, 0.0, None
    for i in range(4000):
        if i % 2 == 0:
            f = wall_x - s + rnd.uniform(-noise, noise)
        v, _ = c.step(t, f, v_odom, (s, 0.0))
        if c.done:
            return c, wall_x - s, wall_x - start
        ds = v * dt
        if wall != 'none' and wall_x - (s + ds) < contact:
            if wall == 'light':
                wall_x = s + ds + contact        # 블록이 밀려남
            else:
                ds = max(0.0, wall_x - contact - s)
        s += ds
        v_odom = ds / dt
        t += dt
    raise AssertionError('끝나지 않음')


def test_light_wall_touch_stops_almost_without_pushing():
    for seed in range(5):
        c, gap, pushed = run(TOUCH, noise=0.002, seed=seed)
        assert c.state == 'docked' and c.touched, (seed, c.reason)
        assert pushed < 0.012 and abs(gap - 0.197) < 0.002, (seed, pushed)


def test_hard_wall_touch_by_stall_or_mismatch():
    c, gap, pushed = run(TOUCH, wall='hard')
    assert c.state == 'docked' and pushed == 0.0 and abs(gap - 0.197) < 1e-6


def test_no_contact_stops_on_stop_dist_floor():
    c, gap, _ = run(TOUCH, wall='none')
    assert c.state == 'docked' and not c.touched and 0.16 < gap < 0.17


def test_wall_pushed_far_from_stop_fails():
    # 앞에 튀어나온 것이 라이다 0.30m 에서 벽에 닿음 (감속 구간 밖) → 밀림으로 실패
    c, _, pushed = run(TOUCH, contact=0.30)
    assert (c.state, c.reason) == ('failed', 'wall_moved') and pushed < 0.04


def test_limit_margin_overshoot():
    cfg = dict(TOUCH, push_tol=0.0, touch_tol=0.0)
    c, _, _ = run(cfg, contact=0.30)                      # 검사를 끄면 밀며 가다 전진 상한에서 멈춤
    assert (c.state, c.reason) == ('failed', 'overshoot')


def test_defaults_unchanged_old_behaviour():
    old = dict(stop_dist=0.18)
    c, gap, pushed = run(old, contact=0.197)              # 12/22 사고 재현: 기본값은 밀며 지나감
    assert c.state != 'docked' or pushed > 0.05
    c, gap, _ = run(old, contact=0.163)                   # 라파캠 (앞이 0.163 에서 닿음): 예전처럼 0.18 에서 정차
    assert c.state == 'docked' and 0.17 < gap < 0.18 and not c.touched


def test_marker_heading_median_and_gate():
    import math
    from tb3_core.dock import MarkerHeading
    h = MarkerHeading(n=5, gate=0.2)
    h.reset(None)
    rnd = random.Random(3)
    true = 0.30                                              # 마커 면 수직 방향 (odom)
    ys = [h.update(0.25, true - 0.25 + rnd.gauss(0, math.radians(0.3))) for _ in range(20)]
    assert all(abs(y - true) < math.radians(0.6) for y in ys[5:])   # 흔들림 0.3° 에서 5장 중앙값
    assert h.update(0.25, true - 0.25 + 0.5) == ys[-1]       # 11° 넘게 튄 값은 버림
    h.reset(-3.10)                                           # ±π 근처에서도 이어짐
    for _ in range(5):
        y = h.update(3.10, -0.06)
    assert abs(math.remainder(y - 3.04, 2 * math.pi)) < 1e-6


def test_flush_with_safety_gap_real_values():
    # 12/22 실물 값: 앞이 라이다 0.187 에서 닿음, 정차 0.20 → 닿지 않고 약 1cm 앞에서 멈춤
    cfg = dict(TOUCH, stop_dist=0.20)
    for seed in range(5):
        c, gap, pushed = run(cfg, contact=0.187, noise=0.002, seed=seed)
        assert c.state == 'docked' and not c.touched and pushed == 0.0, seed
        assert 0.193 < gap < 0.201, (seed, gap)
    c, gap, pushed = run(cfg, contact=0.215, noise=0.002)    # 벽이 생각보다 가까우면 닿음 감지로 멈춤
    assert c.state == 'docked' and c.touched and pushed < 0.012
