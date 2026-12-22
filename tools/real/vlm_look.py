#!/usr/bin/env python3
"""지금 로봇 카메라 화면을 VLM 에 계속 물어 창에 띄움 (YOLO 결과와 나란히). 12/22 가려진 사람 장면 시험용.

    python3 tools/real/vlm_look.py [--sec 180] [--every 3]
창: 카메라 원본 + 위에 VLM 답(사람·자세·표면·가림·더 잘 보이는 쪽, 지연) + YOLO(/person_observation) 점수.
물을 때마다 원본·답을 logs/real/vlm_look_<시각>/ 에 남김. q 또는 Ctrl+C 로 끝.
"""
import argparse, json, os, threading, time

import cv2
import numpy as np
import rclpy
from rclpy.qos import qos_profile_sensor_data as Q
from sensor_msgs.msg import CompressedImage
from std_msgs.msg import String

from tb3_core.vlm_client import VlmClient

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--sec', type=float, default=180); ap.add_argument('--every', type=float, default=3.0)
    ap.add_argument('--topic', default='/camera/camera/color/image_raw/compressed'); a = ap.parse_args()
    out = os.path.join(REPO, 'logs', 'real', time.strftime('vlm_look_%H%M%S')); os.makedirs(out, exist_ok=True)
    rclpy.init(); n = rclpy.create_node('vlm_look'); s = {'img': None, 'obs': None, 'ans': None, 'busy': False, 'k': 0}
    n.create_subscription(CompressedImage, a.topic,
                          lambda m: s.update(img=cv2.imdecode(np.frombuffer(m.data, np.uint8), cv2.IMREAD_COLOR)), Q)
    n.create_subscription(String, '/person_observation', lambda m: s.update(obs=json.loads(m.data)), 10)
    vlm = VlmClient(timeout=20)
    log = open(os.path.join(out, 'answers.txt'), 'a')

    def ask(img):
        t0 = time.time(); ans = vlm.ask(img); dt = time.time() - t0; s['k'] += 1
        o = s['obs'] or {}
        yolo = f'YOLO detected={o.get("detected")} conf={o.get("confidence")} frame_conf={o.get("frame_conf")} posture={o.get("frame_posture") or o.get("posture")}'
        txt = ans.short() if ans else f'실패 {vlm.last_error}'
        s['ans'] = (txt, dt, ans)
        cv2.imwrite(os.path.join(out, f'{s["k"]:03d}_{time.strftime("%H%M%S")}_{ans.person if ans else "fail"}.jpg'), img)
        line = f'{time.strftime("%H:%M:%S")} #{s["k"]} {dt:.1f}s | VLM {txt} | {yolo}'
        print(line, flush=True); log.write(line + '\n'); log.flush()
        s['busy'] = False

    end, last = time.time() + a.sec, 0.0
    try:
        while time.time() < end:
            rclpy.spin_once(n, timeout_sec=0.05)
            img = s['img']
            if img is None:
                continue
            if not s['busy'] and time.time() - last >= a.every:
                s['busy'], last = True, time.time()
                threading.Thread(target=ask, args=(img.copy(),), daemon=True).start()
            v = cv2.resize(img, (960, 720)); o = s['obs'] or {}
            cv2.rectangle(v, (0, 0), (960, 96), (0, 0, 0), -1)
            if s['ans']:
                txt, dt, ans = s['ans']
                ok = ans is not None and ans.person == 'yes'
                cv2.putText(v, f'VLM ({dt:.1f}s): ' + txt[:70], (10, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0) if ok else (0, 200, 255), 2)
            else:
                cv2.putText(v, 'VLM: asking...', (10, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (200, 200, 200), 2)
            fc = o.get('frame_conf')
            cv2.putText(v, f'YOLO: {"person" if o.get("detected") else "none"}  conf {fc if fc is not None else 0:.2f}  '
                           f'posture {o.get("frame_posture") or o.get("posture")}', (10, 72), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                        (0, 255, 0) if o.get('detected') else (180, 180, 180), 2)
            cv2.imshow('VLM look', v)
            if cv2.waitKey(1) & 0xFF == ord('q'):
                break
    except KeyboardInterrupt:
        pass
    print(f'기록: {out}', flush=True)


if __name__ == '__main__':
    main()
