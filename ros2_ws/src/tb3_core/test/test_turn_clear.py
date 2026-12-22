"""제자리 회전 안전 (12/22): 벽에서 회전 반경보다 가까운 목표는 옮긴다."""
from types import SimpleNamespace as NS

from tb3_core.geometry import nearest_turn_clear, turn_clear

R = 0.33


def grid_with_wall(wall_x=0.0, res=0.05, size=60):
    """x < wall_x 는 벽(100), 나머지 빈 곳(0). 원점 (-1.5, -1.5), 3m × 3m."""
    ox = oy = -1.5
    data = []
    for j in range(size):
        for i in range(size):
            cx = ox + (i + 0.5) * res
            data.append(100 if cx < wall_x else 0)
    info = NS(resolution=res, width=size, height=size, origin=NS(position=NS(x=ox, y=oy)))
    return NS(info=info, data=data)


def test_no_costmap_is_clear():
    assert turn_clear(None, 0, 0, R)


def test_near_wall_not_clear_far_clear():
    g = grid_with_wall()
    assert not turn_clear(g, 0.27, 0.0, R)     # 12/22 침실 첫 자리처럼 벽에서 0.27m → 뒤 모서리(0.306)가 긁음
    assert turn_clear(g, 0.40, 0.0, R)


def test_shift_moves_away_from_wall_minimally():
    g = grid_with_wall()
    x, y = nearest_turn_clear(g, 0.25, 0.3, R, 0.20)
    assert x >= 0.33 - 1e-9 and x <= 0.42 and abs(y - 0.3) < 1e-9      # 벽 반대쪽(+x)으로만, 짧게


def test_shift_respects_ok_fn_and_limit():
    g = grid_with_wall()
    assert nearest_turn_clear(g, 0.25, 0.0, R, 0.20, ok_fn=lambda x, y: x < 0.3) is None   # 같은 방 조건에 막힘
    assert nearest_turn_clear(g, 0.05, 0.0, R, 0.10) is None                               # 너무 멀어 못 옮김
    assert nearest_turn_clear(g, 0.5, 0.0, R, 0.20) == (0.5, 0.0)                          # 이미 안전 → 그대로
