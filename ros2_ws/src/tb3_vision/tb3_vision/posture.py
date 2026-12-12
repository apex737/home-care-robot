"""프레임별 결과를 시간 누적해 heartbeat person 필드를 만든다 (ROS·YOLO 무관, 순수 파이썬).

    tr = PostureTracker(window_sec=2.0, lying_ratio=0.7)
    tr.update(frame_result, t=time.monotonic())          # 프레임마다
    obs = tr.observation(now_t, observed_at=iso문자열)    # → person 필드 + 내부용 값

창(window)은 프레임 수가 아니라 '시간(초)'이다. 같은 12프레임이라도 Pi 카메라(약 5fps)는 2.4초,
웹캠(14fps)은 0.86초라서, 프레임 기준이면 입력에 따라 숙이기를 누움으로 확정하는 정도가 달라진다
(12/12 변경). 명세의 '10~15프레임'은 Pi 5fps 기준 2~3초 → window_sec 2.0.

규칙 (step4 설계, 기준 문서 ref/02)
  - 확정 사람(detected): 창 안 프레임 중 30% 이상에서 conf >= person_conf
  - lying 확정: 창 안 프레임 중 lying_ratio(70%) 이상이 'conf >= person_conf 이고 lying'
    (사람이 안 잡힌 프레임은 lying 아님으로 셈). 그리고 관찰한 지 window_sec 가 지나야 함
    → 잠깐 숙이기·넘어질 듯한 동작, 막 보이기 시작한 순간은 확정되지 않음
  - 후보 누움(cand_lying_ratio): conf >= cand_conf(0.30) 기준 같은 비율. 확정은 아니지만 판단 정책이
    '다가가서 다시 보기'(능동 인지)를 고르는 근거 (2단계 판정: 후보 0.30 → 확정 0.55)
  - posture: lying 확정이면 lying, 아니면 창 안 다수결(standing/sitting), 근거 부족하면 unknown
  - activity: 최근 activity_sec 동안 사람이 계속 잡혔을 때 키포인트 이동량(bbox 대각선으로 정규화) 중앙값이
    moving_thresh 미만이면 stationary. 로봇이 움직이는 중이면 의미 없음 → 로봇이 정지했을 때만 쓴다(Step 5)
  - observation_quality: unavailable(카메라 영상 없음) / occluded(사람 후보는 있는데 키포인트 부족) / valid
  - detected: 관찰 불가면 None, 유효 관찰에서 미발견이면 False
"""
import math
from collections import deque


class PostureTracker:
    def __init__(self, window_sec=2.0, lying_ratio=0.7, detect_ratio=0.3, person_conf=0.55, cand_conf=0.30,
                 min_kps=6, activity_sec=1.5, moving_thresh=0.02, stale_sec=2.0, min_frames=4):
        self.window_sec = window_sec
        self.lying_ratio = lying_ratio
        self.detect_ratio = detect_ratio
        self.person_conf = person_conf
        self.cand_conf = cand_conf
        self.min_kps = min_kps
        self.activity_sec = activity_sec
        self.moving_thresh = moving_thresh
        self.stale_sec = stale_sec
        self.min_frames = min_frames          # 창 안 프레임이 이보다 적으면 확정하지 않음 (입력이 너무 느릴 때)
        self.frames = deque()
        self.first_t = None                   # reset 이후 첫 프레임 시각
        self.last_t = None

    def reset(self):
        """로봇이 움직여 시점이 바뀌었을 때 등, 누적을 버리고 새로 판단."""
        self.frames.clear()
        self.first_t = None

    def update(self, fr, t):
        """fr: FrameResult 또는 같은 키를 가진 dict (conf, frame_posture, kps, kx, kc, box, face_ok)."""
        g = fr.get if isinstance(fr, dict) else (lambda k, d=None: getattr(fr, k, d))
        self.frames.append({'t': t, 'conf': g('conf', 0.0) or 0.0, 'posture': g('frame_posture', 'unknown'),
                            'kps': g('kps', 0) or 0, 'kx': g('kx'), 'kc': g('kc'), 'box': g('box'),
                            'face_ok': bool(g('face_ok', False))})
        if self.first_t is None:
            self.first_t = t
        self.last_t = t
        keep = max(self.window_sec, self.activity_sec) + 0.5
        while self.frames and self.frames[0]['t'] < t - keep:
            self.frames.popleft()

    def observation(self, now_t, observed_at=None, kp_ok=0.5):
        out = {'detected': None, 'confidence': None, 'posture': 'unknown', 'activity': 'unknown',
               'observation_quality': 'unavailable', 'observed_at': None,
               # 아래는 인터페이스 밖 내부용 (상태기계·디버그)
               'candidate': False, 'lying_ratio': 0.0, 'cand_lying_ratio': 0.0, 'lying_confirmed': False,
               'face_ok': False, 'box': None, 'frames': 0, 'observed_sec': 0.0}
        if self.last_t is None or now_t - self.last_t > self.stale_sec:
            return out                      # 카메라 영상이 끊김 → 관찰 불가
        win = [f for f in self.frames if f['t'] > self.last_t - self.window_sec]
        n = len(win)
        observed = self.last_t - self.first_t
        out.update(frames=n, observed_sec=round(observed, 2), observed_at=observed_at)
        dets = [f for f in win if f['conf'] >= self.person_conf]
        last = win[-1]
        out['candidate'] = any(f['conf'] >= self.cand_conf for f in win)
        lying = sum(1 for f in win if f['conf'] >= self.person_conf and f['posture'] == 'lying')
        cand_lying = sum(1 for f in win if f['conf'] >= self.cand_conf and f['posture'] == 'lying')
        out['lying_ratio'] = round(lying / n, 3)
        out['cand_lying_ratio'] = round(cand_lying / n, 3)
        # 관찰 시간이 창 길이에 못 미치면(막 보이기 시작) 확정 보류. 프레임 간격만큼은 봐 줌
        full = observed >= self.window_sec * 0.9 and n >= self.min_frames
        out['lying_confirmed'] = full and out['lying_ratio'] >= self.lying_ratio

        detected = len(dets) >= max(1, math.ceil(self.detect_ratio * n))
        if out['candidate'] and not detected and last['conf'] >= self.cand_conf and last['kps'] < self.min_kps:
            out['observation_quality'] = 'occluded'
        else:
            out['observation_quality'] = 'valid'
        out['detected'] = detected
        if not detected:
            return out
        out['confidence'] = round(sorted(f['conf'] for f in dets)[len(dets) // 2], 3)
        out['box'] = dets[-1]['box']
        out['face_ok'] = any(f['face_ok'] for f in dets[-3:])
        if out['lying_confirmed']:
            out['posture'] = 'lying'
        else:
            votes = {}
            for f in dets:
                if f['posture'] in ('standing', 'sitting'):
                    votes[f['posture']] = votes.get(f['posture'], 0) + 1
            if votes:
                best = max(votes, key=votes.get)
                if votes[best] >= len(dets) / 2:
                    out['posture'] = best
        out['activity'] = self._activity(kp_ok)
        return out

    def _activity(self, kp_ok):
        seq = [f for f in self.frames if f['t'] > self.last_t - self.activity_sec]
        if self.last_t - self.first_t < self.activity_sec * 0.9 or len(seq) < 3 or \
                any(f['conf'] < self.cand_conf or f['kx'] is None for f in seq):
            return 'unknown'                # 연속으로 잡혀야 판단
        moves = []
        for a, b in zip(seq, seq[1:]):
            diag = math.hypot(b['box'][2] - b['box'][0], b['box'][3] - b['box'][1]) or 1.0
            d = [math.hypot(b['kx'][k][0] - a['kx'][k][0], b['kx'][k][1] - a['kx'][k][1])
                 for k in range(17) if a['kc'][k] >= kp_ok and b['kc'][k] >= kp_ok]
            if d:
                d.sort()
                # 프레임 간격이 달라도 같은 기준이 되게 '초당 이동량'으로 (5fps 기준 값으로 환산)
                dt = max(b['t'] - a['t'], 1e-3)
                moves.append(d[len(d) // 2] / diag * (0.2 / dt))
        if len(moves) < 2:
            return 'unknown'
        moves.sort()
        return 'stationary' if moves[len(moves) // 2] < self.moving_thresh else 'moving'
