"""복약 다가가기 (12/22): 사람 확인 → 사람 앞 close_gap 까지 전진 → 전달 → 대기 → 후진 → done."""
from tb3_core.medication import MedicationConfig, MedicationFlow


def _run(cfg, front_fn, ticks=600):
    f = MedicationFlow('c1', (1.0, 0.0), cfg)
    x, t, acts = 0.0, 0.0, []
    person = {'detected': True, 'confidence': 0.9, 'frame_conf': 0.9}
    nav = 'idle'
    for _ in range(ticks):
        a = f.step(t, nav_state=nav, obs=person, pose=(x, 0.0, 0.0),
                   pick=lambda *_: [(0.3, 0.0, 0.0)], front=front_fn(x), bearing=0.0)
        nav = 'moving' if any(k[0] == 'go_to' for k in a) else ('arrived' if nav == 'moving' else nav)
        for k in a:
            if k[0] == 'go_to':
                x = k[1]
            if k[0] == 'creep':
                x += k[1] * 0.2
        acts += a
        t += 0.2
        if f.done:
            break
    return f, acts, x


def test_closes_to_gap_then_delivers_waits_backs_off():
    cfg = MedicationConfig(close_gap=0.05, look_sec=1.0, wait_sec=2.0)
    wall = 1.0                                             # 사람 다리까지 라이다 거리 = wall - x
    f, acts, x = _run(cfg, lambda x: wall - x)
    says = [i for i, a in enumerate(acts) if a[0] == 'say']
    creeps = [a for a in acts[:says[0]] if a[0] == 'creep']
    assert creeps and all(a[1] > 0 for a in creeps)
    assert f.state == 'delivered' and f.done
    assert f.close_note.startswith('틈 ') and float(f.close_note.split()[1][:-2]) <= 5.0
    back = [a for a in acts[says[0]:] if a[0] == 'creep']
    assert back and all(a[1] < 0 for a in back)
    assert wall - x >= cfg.lidar_to_tip + 0.05 + 0.2      # 0.25m 물러남


def test_no_close_when_nothing_in_front_or_disabled():
    f, acts, _ = _run(MedicationConfig(close_gap=0.05, look_sec=1.0, wait_sec=1.0), lambda x: 3.0)
    assert f.state == 'delivered' and not any(a[0] == 'creep' for a in acts)
    f, acts, _ = _run(MedicationConfig(look_sec=1.0, wait_sec=1.0), lambda x: 0.8)
    assert f.state == 'delivered' and not any(a[0] == 'creep' for a in acts)
