"""기상 지연 시연 계산: 14일 첫 활동 시각 → 평균·표준편차 → 오늘 아침을 가상 시각으로 재생. 서버·ROS 없이 계산만 한다.

출동 기준은 평균 + max(60분, 3 × 모집단 표준편차). 넘으면 result['dispatch'] 가 True 이고,
부르는 쪽(demo_scenario.py)이 관제 서버에 check_resident 를 등록한다.
"""
import re
import statistics


def _minute(value):
    if not isinstance(value, str) or not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', value):
        raise ValueError('HH:MM 이어야 함')
    m = int(value[:2]) * 60 + int(value[3:])
    if m >= 720:
        raise ValueError('오전 시각만 받음')
    return m


def _clock(m):
    return f'{m // 60:02d}:{m % 60:02d}'


def replay(data):
    history = data['first_activity']
    if not isinstance(history, list) or len(history) != 14:
        raise ValueError('아침 첫 활동 14개가 필요')
    samples = [_minute(t) for t in history]
    avg, std = statistics.mean(samples), statistics.pstdev(samples)
    limit = avg + max(60, 3 * std)
    times = [_minute(t) for t in data['timeline']]
    if not times or times != sorted(set(times)):
        raise ValueError('timeline 은 늘어나는 시각이어야 함')
    today = data['today_first_activity']
    wake = None if today is None else _minute(today)
    frames = []
    for t in times:
        state = 'awake' if wake is not None and wake <= t else 'delayed' if t > limit else 'waiting'
        frames.append(dict(time=_clock(t), state=state, delay_min=round(t - avg)))
        if state != 'waiting':
            break
    return dict(mean=_clock(round(avg)), std_min=round(std, 2), threshold_min=round(limit, 2),
                first_eligible=_clock(int(limit) + 1) if limit < 719 else None,
                frames=frames, dispatch=state == 'delayed')
