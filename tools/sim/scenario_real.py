#!/usr/bin/env python3
"""실물 아레나 시연 4장면 자동 실행·판정 (tools/sim/real_arena.sh up 상태에서).

    python3 tools/sim/scenario_real.py 1,2,3,4 [--repeat N]
      1 HOME → 침실 확인(사람 없음) → 해제 → HOME 도킹
      2 HOME → 침실 복약 배달(선 사람) → 전달 → HOME 도킹   (사람 앞 틈을 Gazebo 실제 위치로 잼)
      3 HOME → 침실 낙상(바닥에 누움) 발견 → 해제 → HOME 도킹
      4 HOME → 침실 가려진 사람(가로로 세운 블록 뒤에 누움, 발만 보임) → 보이는 자리로 옮겨 발견 → 해제 → HOME 도킹
결과: $TB3_SIM_OUT/scenario_real.txt 에 장면별 한 줄씩 덧붙임 (통과 여부, 걸린 시간, 잰 값)
마네킹·블록 자리는 실물 아레나 지도 좌표 (12/21 지도, ~/maps/real-home_rooms.yaml 과 같은 좌표계)
"""
import argparse
import importlib.util
import json
import math
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location('s5', os.path.join(HERE, 'step5_sim_test.py'))
s5 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s5)
say, post, hb, events, wait, spawn, delete = s5.say, s5.post, s5.hb, s5.events, s5.wait, s5.spawn, s5.delete
sys.path.insert(0, os.path.join(HERE, '../../ros2_ws/src/tb3_home'))
from tb3_home.gen_world_real import BED_XY, BRICK, bricks_model  # noqa: E402

FRONT_TIP = 0.123                                   # 리얼센스 앞면 (base_footprint +x)
MED = ('standing', -1.95, 0.15, -1.20)              # 약 받는 자리(med_spot)에 선 사람, 침실 문 쪽을 봄
FALL = ('lying_side', -1.95, 0.05, 0.0)             # 침실 바닥 (침대 구역에서 0.27m 밖), 몸이 x 방향
# 장면 4 (12/22 사용자 배치): 침대 블록 2개를 침실 오른쪽 벽(칸막이, 침실 쪽 면 x≈-1.49)과 나란히 일렬로 세워 가림막,
# 마네킹은 블록과 벽 사이 바닥에 누움, 문 쪽(-y) 끝으로 발만 나옴. 블록 높이 0.11 > 누운 마네킹 0.084
OCC_BRICKS = (-1.62, 0.03, math.pi / 2)             # 길이 0.46 이 y 방향 (y -0.20 ~ 0.26), 벽과 틈 약 0.10
OCC_FIG = ('lying_side', -1.545, -0.16, math.pi / 2)  # 머리 +y, 발 끝 y≈-0.25 (블록 끝 -0.20 에서 5cm 나옴)
RESULT_FILE = os.path.join(s5.S, 'scenario_real.txt')
LAST_END = [0.0]


def entity(name):
    """Gazebo 실제 위치 (x, y, yaw)."""
    r = subprocess.run(['ros2', 'service', 'call', '/gazebo/get_entity_state', 'gazebo_msgs/srv/GetEntityState',
                        f'{{name: {name}, reference_frame: world}}'], capture_output=True, text=True, timeout=20).stdout
    try:
        g = lambda k: float(r.split(f'{k}=')[1].split(',')[0].split(')')[0])
        x, y = g('x'), g('y')
        qz, qw = float(r.split('orientation=')[1].split('z=')[1].split(',')[0]), float(r.split('w=')[-1].split(')')[0])
        return x, y, 2 * math.atan2(qz, qw)
    except Exception:  # noqa: BLE001
        return None


def spawn_sdf(name, sdf):
    r = subprocess.run(['ros2', 'run', 'gazebo_ros', 'spawn_entity.py', '-entity', name, '-stdin'], input=sdf,
                       capture_output=True, text=True, timeout=60)
    return 'Successfully' in r.stdout + r.stderr


def docked(sec=200):
    return wait(lambda: (h := hb()) and h.get('docked') and h['mode'] == 'idle', sec, step=1.0)


def cooldown():
    left = 65 - (time.monotonic() - LAST_END[0])           # 같은 자리 무시 60초 (real_arena.yaml)
    if left > 0:
        say(f'같은 자리 무시 시간 {left:.0f}초 대기'); time.sleep(left)


def end_and_dock(eid):
    post('/mock/command', {'command': 'end_emergency', 'event_id': eid, 'ttl': 30})
    LAST_END[0] = time.monotonic(); t = time.monotonic()
    d = docked(); return bool(d), time.monotonic() - t


def check_run(tag, fig=None):
    """check_resident → 결과 이벤트까지. 반환 (eid, 결과 이벤트, 걸린 시간)."""
    n0 = len(events()); t0 = time.monotonic()
    post('/mock/command', {'command': 'check_resident', 'ttl': 30})
    st = wait(lambda: [e for e in events()[n0:] if e['type'] == 'emergency_started'], 20, step=0.5)
    if not st:
        return None, None, 0
    eid = st[0]['event_id']
    res = wait(lambda: [x for x in events()[n0:] if x.get('event_id') == eid and x['type'] in ('person_found', 'person_not_found')],
               240, step=0.5)
    return eid, (res[0] if res else None), time.monotonic() - t0


def scene1():
    eid, r, dt = check_run('1')
    ok = bool(r and r['type'] == 'person_not_found' and 'bedroom' in (r.get('detail') or {}).get('checked_rooms', []))
    d, dt2 = end_and_dock(eid) if eid else (False, 0)
    return ok and d, f'사람없음 {"OK" if ok else "NG"} {dt:.0f}s, 도킹 {"OK" if d else "NG"} {dt2:.0f}s'


def scene2():
    if not spawn(*MED):
        return False, '마네킹 실패'
    n0 = len(events()); t0 = time.monotonic()
    c = post('/mock/command', {'command': 'deliver_medication', 'ttl': 30}); cid = c['command_id']
    deliv = wait(lambda: (h := hb()) and h.get('medication') == {'command_id': cid, 'state': 'delivered'}, 240, step=0.5)
    t1 = time.monotonic() - t0
    gap = None
    rb, fg = entity('waffle'), entity('figure')
    if rb and fg:
        tip = (rb[0] + FRONT_TIP * math.cos(rb[2]), rb[1] + FRONT_TIP * math.sin(rb[2]))
        gap = math.dist(tip, fg[:2]) - 0.024                    # 선 마네킹 몸 두께 절반 (0.048/2)
    d = docked(); delete()
    ok = bool(deliv and d and len(events()) == n0)
    gs = f'{gap * 100:.1f}cm' if gap is not None else '?'
    return ok, f'전달 {"OK" if deliv else "NG"} {t1:.0f}s, 사람 앞 틈 {gs}, 도킹 {"OK" if d else "NG"}'


def scene3():
    cooldown()
    if not spawn(*FALL):
        return False, '마네킹 실패'
    eid, r, dt = check_run('3')
    ev = (r or {}).get('evidence') or {}
    ok = bool(r and r['type'] == 'person_found' and ev.get('surface') == 'floor')
    sev = [x['severity'] for x in events() if x.get('event_id') == eid and x.get('severity')]
    d, dt2 = end_and_dock(eid) if eid else (False, 0)
    delete()
    return ok and d, f'바닥 발견 {"OK" if ok else "NG"} {dt:.0f}s ({ev.get("surface")}, {ev.get("posture")}, 심각도 {sev[-1] if sev else "?"}), 도킹 {"OK" if d else "NG"} {dt2:.0f}s'


def scene4():
    cooldown()
    delete('bed')                                               # 침대 블록을 치우고 가로로 세워 가림막으로
    ok_b = spawn_sdf('bricks', bricks_model('bricks', *OCC_BRICKS, layout='row'))
    if not (ok_b and spawn(*OCC_FIG)):
        return False, '장면 배치 실패'
    eid, r, dt = check_run('4')
    ev = (r or {}).get('evidence') or {}
    moves = [x for x in events() if x.get('event_id') == eid and x['type'] == 'assessment_updated']
    ok = bool(r and r['type'] == 'person_found' and ev.get('surface') == 'floor')
    d, dt2 = end_and_dock(eid) if eid else (False, 0)
    delete(); delete('bricks')
    spawn_sdf('bed', bricks_model('bed', *BED_XY, 0.0))         # 침대 되돌림
    return ok and d, f'가려진 사람 발견 {"OK" if ok else "NG"} {dt:.0f}s ({ev.get("surface")}, {ev.get("posture")}, 갱신 {len(moves)}), 도킹 {"OK" if d else "NG"} {dt2:.0f}s'


SCENES = {'1': scene1, '2': scene2, '3': scene3, '4': scene4}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('scenes', nargs='?', default='1,2,3,4'); ap.add_argument('--repeat', type=int, default=1)
    a = ap.parse_args()
    if not docked(240):
        raise SystemExit('HOME 정차 대기 실패 (real_arena.sh up 이 떠 있나요?)')
    rows = []
    for k in range(a.repeat):
        for sc in a.scenes.split(','):
            t = time.monotonic(); say(f'=== 장면 {sc} ({k + 1}/{a.repeat}) ===')
            try:
                ok, note = SCENES[sc]()
            except Exception as e:  # noqa: BLE001
                ok, note = False, f'예외 {e!r}'
            line = f'{time.strftime("%m-%d %H:%M:%S")} 장면{sc} {"통과" if ok else "실패"} {time.monotonic() - t:.0f}s | {note}'
            say(line); rows.append(line)
            with open(RESULT_FILE, 'a', encoding='utf-8') as f:
                f.write(line + '\n')
            time.sleep(3)
    print('\n'.join(rows))
    print(f'통과 {sum("통과" in r for r in rows)}/{len(rows)}')


if __name__ == '__main__':
    main()
