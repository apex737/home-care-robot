#!/usr/bin/env python3
"""시연 영상 녹화 (노트북): 왼쪽 비전 판정 화면, 오른쪽 지도(로봇 위치·지나온 길·방 이름) + 판정 상태를 한 장으로 합쳐 mp4 로 저장.

    python3 tools/real/demo_rec.py 출력.mp4 [--fps 10] [--sec 600]      Ctrl+C 또는 /tmp/demo_rec_stop 파일로 끝냄
화면도 같이 띄운다 (--no-show 로 끔). 영상 토픽은 /vision/annotated/compressed (노트북 안에서 나오므로 Wi-Fi 를 더 쓰지 않음)
"""
import argparse, json, math, os, signal, time

import cv2, numpy as np, rclpy, yaml
from rclpy.qos import qos_profile_sensor_data
from rclpy.time import Time
from sensor_msgs.msg import CompressedImage
from std_msgs.msg import String
from tf2_ros import Buffer, TransformListener

W, H = 960, 720                      # 왼쪽 카메라 칸 (640x480 의 1.5배)
MW = 640                             # 오른쪽 지도 칸 폭
STOP = '/tmp/demo_rec_stop'


def load_map():
    m = os.path.realpath(os.path.expanduser('~/maps/current.yaml')); y = yaml.safe_load(open(m))
    im = cv2.imread(os.path.join(os.path.dirname(m), y['image']), 0)
    rooms = yaml.safe_load(open(m.replace('.yaml', '_rooms.yaml')))
    return im, y['resolution'], y['origin'][:2], rooms


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('out'); ap.add_argument('--fps', type=float, default=10)
    ap.add_argument('--sec', type=float, default=600); ap.add_argument('--no-show', action='store_true'); a = ap.parse_args()
    im, res, (ox, oy), rooms = load_map(); mh, mw = im.shape
    # 방 구역이 들어가게 잘라 오른쪽 칸 폭에 맞춤
    xs = [p[0] for r in rooms['rooms'].values() for p in r]; ys = [p[1] for r in rooms['rooms'].values() for p in r]
    x0, x1, y0, y1 = min(xs) - .15, max(xs) + .15, min(ys) - .15, max(ys) + .15
    s = MW / (x1 - x0); MH = int((y1 - y0) * s)
    P = lambda x, y: (int((x - x0) * s), int((y1 - y) * s))
    base = np.full((MH, MW, 3), 235, np.uint8)
    for v in range(mh):
        for u in range(mw):
            if im[v, u] < 50:
                x, y = ox + (u + .5) * res, oy + (mh - v - .5) * res
                cv2.rectangle(base, P(x - res / 2, y + res / 2), P(x + res / 2, y - res / 2), (40, 40, 40), -1)
    for name, poly in rooms['rooms'].items():
        c = np.mean(poly, 0); cv2.putText(base, {'living': '거실 living', 'bedroom': '침실 bedroom'}.get(name, name).split()[-1],
                                          P(c[0] - .25, c[1]), 0, .7, (150, 120, 60), 2, cv2.LINE_AA)
    for poly in rooms.get('lying_allowed_zones', {}).values():
        cv2.polylines(base, [np.array([P(*p) for p in poly])], True, (60, 60, 220), 2)
        cv2.putText(base, 'bed', P(poly[0][0], poly[0][1] - .06), 0, .5, (60, 60, 220), 1, cv2.LINE_AA)
    if 'dock' in rooms:
        fx, fy, _ = rooms['dock']['front']; cv2.putText(base, 'HOME', P(fx + .2, fy - .12), 0, .55, (0, 130, 0), 2, cv2.LINE_AA)

    rclpy.init(); n = rclpy.create_node('demo_rec'); buf = Buffer(); _l = TransformListener(buf, n)
    st = {'img': None, 'obs': None, 'vlm': None, 'vlm_t': 0.0}
    n.create_subscription(CompressedImage, '/vision/annotated/compressed', lambda m: st.update(img=bytes(m.data)), qos_profile_sensor_data)
    n.create_subscription(String, '/person_observation', lambda m: st.update(obs=json.loads(m.data)), 10)
    # 12/22: 로봇 노드의 VLM 판단 (robot_node /tb3/vlm_status) → 카메라 화면 아래 띠 + 상태 칸에 표시
    n.create_subscription(String, '/tb3/vlm_status', lambda m: st.update(vlm=json.loads(m.data), vlm_t=time.time()), 10)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    vw = cv2.VideoWriter(a.out, cv2.VideoWriter_fourcc(*'mp4v'), a.fps, (W + MW, H))
    trail, stop, t0, nf = [], [False], time.time(), 0
    signal.signal(signal.SIGINT, lambda *_: stop.__setitem__(0, True)); signal.signal(signal.SIGTERM, lambda *_: stop.__setitem__(0, True))
    if os.path.exists(STOP):
        os.remove(STOP)
    nxt = time.time()
    while not stop[0] and time.time() - t0 < a.sec and not os.path.exists(STOP):
        rclpy.spin_once(n, timeout_sec=.01)
        if time.time() < nxt:
            continue
        nxt += 1 / a.fps
        f = np.zeros((H, W + MW, 3), np.uint8)
        if st['img']:
            g = cv2.imdecode(np.frombuffer(st['img'], np.uint8), 1)
            if g is not None:
                f[:, :W] = cv2.resize(g, (W, H))
        else:
            cv2.putText(f, 'camera ...', (40, 60), 0, 1, (200, 200, 200), 2)
        m = base.copy(); pose = None
        try:
            if buf.can_transform('map', 'base_footprint', Time()):
                tr = buf.lookup_transform('map', 'base_footprint', Time()).transform; q = tr.rotation
                pose = (tr.translation.x, tr.translation.y, math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z)))
        except Exception:
            pass
        if pose:
            if not trail or math.dist(trail[-1], pose[:2]) > .02:
                trail.append(pose[:2])
            if len(trail) > 1:
                cv2.polylines(m, [np.array([P(*p) for p in trail])], False, (230, 150, 30), 3, cv2.LINE_AA)
            c = P(*pose[:2]); cv2.circle(m, c, int(.105 * s), (230, 120, 0), -1, cv2.LINE_AA)
            # 카메라 시야 (화각 55.6°, 1.5m)
            for d in (-.485, .485):
                cv2.line(m, c, P(pose[0] + 1.5 * math.cos(pose[2] + d), pose[1] + 1.5 * math.sin(pose[2] + d)), (230, 120, 0), 1, cv2.LINE_AA)
            cv2.line(m, c, P(pose[0] + .2 * math.cos(pose[2]), pose[1] + .2 * math.sin(pose[2])), (255, 255, 255), 3, cv2.LINE_AA)
        f[:MH, W:] = m[:H]
        o = st['obs'] or {}; y = MH + 34
        lines = [f'{time.strftime("%H:%M:%S")}  +{time.time() - t0:5.1f}s',
                 f'person: {"YES" if o.get("detected") else "no"}  conf {o.get("confidence") or o.get("frame_conf") or 0:.2f}',
                 f'posture: {o.get("posture", "-")}   lying confirmed: {"YES" if o.get("lying_confirmed") else "no"}',
                 f'candidate: {"yes" if o.get("candidate") else "no"}   lying ratio {o.get("cand_lying_ratio") or o.get("lying_ratio") or 0:.2f}']
        for t in lines:
            cv2.putText(f, t, (W + 16, y), 0, .65, (230, 230, 230), 1, cv2.LINE_AA); y += 32
        v = st['vlm']
        if v and time.time() - st['vlm_t'] < 60:
            ans = v.get('answer') or {}
            if v.get('state') == 'asking':
                big, sm, col = 'VLM: asking...', 'YOLO saw no person -> ask VLM (Qwen3-VL-4B)', (0, 220, 255)
            else:
                ok = v.get('decision', '').startswith('person')
                big = f'VLM: {v.get("decision", "").upper()}'
                sm = (f'person={ans.get("person")} posture={ans.get("posture")} occluded={ans.get("occluded_by")} '
                      f'({v.get("sec")}s)') if ans else 'no answer'
                col = (60, 230, 60) if ok else (0, 160, 255)
            cv2.rectangle(f, (0, H - 92), (W, H), (0, 0, 0), -1)
            cv2.putText(f, big, (16, H - 52), 0, 1.0, col, 2, cv2.LINE_AA)
            cv2.putText(f, sm, (16, H - 18), 0, .62, (230, 230, 230), 1, cv2.LINE_AA)
            cv2.putText(f, 'VLM: ' + (sm if v.get('state') != 'asking' else 'asking'), (W + 16, y), 0, .55, col, 1, cv2.LINE_AA)
        vw.write(f); nf += 1
        if not a.no_show:
            cv2.imshow('demo_rec', f)
            if cv2.waitKey(1) & 0xFF in (27, ord('q')):
                break
    vw.release(); print(f'저장: {a.out} ({nf}장, {time.time() - t0:.0f}초)', flush=True)


if __name__ == '__main__':
    main()
