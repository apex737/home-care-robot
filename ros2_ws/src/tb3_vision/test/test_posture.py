import numpy as np
import pytest

from tb3_vision.posture import PostureTracker

cv2 = pytest.importorskip('cv2')
from tb3_vision.pose_core import classify, unrotate  # noqa: E402

# 키포인트 17개 만들기: 이름 → (x, y). 지정 안 한 점은 conf 0
IDX = {'nose': 0, 'leye': 1, 'reye': 2, 'lear': 3, 'rear': 4, 'lsho': 5, 'rsho': 6,
       'lhip': 11, 'rhip': 12, 'lkne': 13, 'rkne': 14}


def kp(**pts):
    kx = np.zeros((17, 2))
    kc = np.zeros(17)
    for name, (x, y) in pts.items():
        kx[IDX[name]] = (x, y)
        kc[IDX[name]] = 0.9
    return kc, kx


STAND = kp(nose=(100, 20), leye=(95, 15), lear=(90, 18), lsho=(90, 50), rsho=(110, 50),
           lhip=(92, 120), rhip=(108, 120), lkne=(92, 180), rkne=(108, 180))
SIT = kp(lsho=(90, 50), rsho=(110, 50), lhip=(92, 120), rhip=(108, 120), lkne=(150, 125), rkne=(165, 128))
LIE = kp(nose=(20, 100), lsho=(50, 90), rsho=(50, 110), lhip=(120, 92), rhip=(120, 108))


def test_classify_standing_sitting_lying():
    assert classify(*STAND, box=(80, 10, 120, 240))[0] == 'standing'
    assert classify(*SIT, box=(80, 40, 170, 140))[0] == 'sitting'
    assert classify(*LIE, box=(10, 80, 200, 120))[0] == 'lying'


def test_classify_bending_is_unknown():
    bend = kp(lsho=(145, 70), rsho=(149, 74), lhip=(92, 120), rhip=(108, 120))   # 몸통 중심선 약 46°
    assert classify(*bend, box=(80, 60, 140, 200))[0] == 'unknown'


def test_waist_bend_is_not_lying():
    # 옆모습 허리 굽힘 (12/12 웹캠 실측): 몸통 수평, 허벅지 세로로 무릎이 엉덩이 아래
    bend = kp(lsho=(200, 80), rsho=(205, 82), lhip=(100, 100), rhip=(104, 102), lkne=(108, 180), rkne=(112, 182))
    assert classify(*bend, box=(80, 60, 230, 260))[0] == 'unknown'


def test_lying_with_knees_up_is_still_lying():
    # 등 대고 누워 무릎 세움: 허벅지는 세로지만 무릎이 엉덩이보다 '위'
    knees_up = kp(lsho=(40, 150), rsho=(42, 152), lhip=(120, 150), rhip=(122, 152), lkne=(135, 90), rkne=(137, 92))
    assert classify(*knees_up, box=(20, 80, 200, 170))[0] == 'lying'


def test_classify_aspect_fallback_when_no_torso():
    kc, kx = kp(nose=(20, 100))
    assert classify(kc, kx, box=(0, 80, 200, 120))[0] == 'lying'      # W/H 5 > 1.25
    assert classify(kc, kx, box=(0, 0, 50, 200))[0] == 'unknown'


def test_wide_box_upright_torso_is_not_standing():
    # 발이 카메라 쪽으로 누운 사람: 몸통은 세로로 보이지만 박스가 넓음 (실측 W/H 0.94)
    feet = kp(lsho=(90, 50), rsho=(110, 50), lhip=(92, 120), rhip=(108, 120), lkne=(92, 150), rkne=(108, 150))
    assert classify(*feet, box=(40, 40, 170, 180))[0] == 'unknown'      # W/H 0.93
    assert classify(*feet, box=(80, 10, 120, 240))[0] == 'standing'     # W/H 0.17


def test_no_legs_visible_is_unknown_not_standing():
    # 앉았는데 무릎이 화면 밖·가려짐 (12/12 웹캠 오판 사례): 몸통만 세로
    upper = kp(nose=(100, 20), lsho=(90, 50), rsho=(110, 50), lhip=(92, 120), rhip=(108, 120))
    assert classify(*upper, box=(80, 10, 120, 125))[0] == 'unknown'


def test_face_ok():
    assert classify(*STAND, box=(80, 10, 120, 240))[4] is True
    assert classify(*SIT, box=(80, 40, 170, 140))[4] is False


def test_unrotate_roundtrip():
    W, H = 640, 480
    img = np.zeros((H, W), np.uint8)
    img[100, 500] = 255                                           # 원본 (x=500, y=100)
    for variant, code in (('cw', cv2.ROTATE_90_CLOCKWISE), ('ccw', cv2.ROTATE_90_COUNTERCLOCKWISE)):
        r = cv2.rotate(img, code)
        y, x = np.argwhere(r == 255)[0]
        back = unrotate(np.array([[x, y]], float), variant, W, H)[0]
        assert np.allclose(back, (500, 100), atol=1), (variant, back)


# ---------------------------------------------------------------- 시간 누적 (창 = 초)
def frame(conf, posture, box=(0, 0, 100, 200), kxy=None, kps=10):
    kc = [0.9] * 17
    kx = kxy if kxy is not None else [[10.0 * i, 5.0 * i] for i in range(17)]
    return {'conf': conf, 'frame_posture': posture, 'kps': kps, 'kc': kc, 'kx': kx, 'box': box, 'face_ok': True}


def feed(tr, frames, fps=5, t0=0.0):
    t = t0
    for f in frames:
        tr.update(f, t)
        t += 1.0 / fps
    return t - 1.0 / fps


def seq(fps, *parts):
    """parts: (초, conf, posture) → 해당 fps 의 프레임 리스트"""
    out = []
    for sec, conf, posture in parts:
        out += [frame(conf, posture)] * int(round(sec * fps))
    return out


def ever_confirmed(tr, frames, fps):
    t, hit = 0.0, False
    for f in frames:
        tr.update(f, t)
        hit = hit or tr.observation(t)['lying_confirmed']
        t += 1.0 / fps
    return hit


def test_unavailable_when_no_frames_or_stale():
    tr = PostureTracker()
    o = tr.observation(0.0)
    assert o['detected'] is None and o['observation_quality'] == 'unavailable'
    t = feed(tr, [frame(0.9, 'standing')])
    assert tr.observation(t + 5.0)['observation_quality'] == 'unavailable'


def test_empty_scene_is_valid_not_detected():
    tr = PostureTracker()
    t = feed(tr, [frame(0.0, 'unknown', box=None, kps=0)] * 12)
    o = tr.observation(t)
    assert o['detected'] is False and o['observation_quality'] == 'valid'


@pytest.mark.parametrize('fps', [5, 10, 14])
def test_lying_confirmed_only_after_window(fps):
    tr = PostureTracker(window_sec=2.0)
    t = feed(tr, seq(fps, (1.5, 0.8, 'lying')), fps)
    assert not tr.observation(t)['lying_confirmed']          # 아직 2초 안 됨
    t = feed(tr, seq(fps, (1.0, 0.8, 'lying')), fps, t0=t + 1.0 / fps)
    o = tr.observation(t)
    assert o['lying_confirmed'] and o['posture'] == 'lying' and o['detected'] is True


@pytest.mark.parametrize('fps', [5, 10, 14])
def test_lying_needs_70_percent(fps):
    # 2초 창 중 60% 만 누움 → 확정 안 됨
    tr = PostureTracker(window_sec=2.0)
    frames = seq(fps, (2.0, 0.9, 'standing'), (0.8, 0.9, 'standing'), (1.2, 0.9, 'lying'))
    assert not ever_confirmed(tr, frames, fps)


@pytest.mark.parametrize('fps', [5, 10, 14])
def test_one_second_bend_never_confirmed(fps):
    # 서 있다가 1초 허리 굽힘(프레임상 누움) 후 다시 섬. 프레임 12장 창이면 14fps 에서 확정되던 경우
    frames = seq(fps, (2.0, 0.9, 'standing'), (1.0, 0.9, 'lying'), (2.0, 0.9, 'standing'))
    assert not ever_confirmed(PostureTracker(window_sec=2.0), frames, fps)


def test_brief_bend_posture_stays_standing():
    tr = PostureTracker()
    t = feed(tr, seq(10, (1.2, 0.9, 'standing'), (0.6, 0.9, 'lying'), (0.4, 0.9, 'standing')), 10)
    o = tr.observation(t)
    assert not o['lying_confirmed'] and o['posture'] == 'standing'


def test_candidate_lying_not_confirmed():
    tr = PostureTracker()
    t = feed(tr, seq(5, (3.0, 0.40, 'lying')))              # 후보 conf 만
    o = tr.observation(t)
    assert o['detected'] is False and o['candidate'] and o['cand_lying_ratio'] == 1.0
    assert not o['lying_confirmed']


def test_reset_restarts_window():
    tr = PostureTracker()
    t = feed(tr, seq(5, (3.0, 0.9, 'lying')))
    assert tr.observation(t)['lying_confirmed']
    tr.reset()                                               # 로봇이 움직여 시점이 바뀜
    t = feed(tr, seq(5, (0.6, 0.9, 'lying')), t0=t + 0.2)
    assert not tr.observation(t)['lying_confirmed']


def test_occluded():
    tr = PostureTracker()
    t = feed(tr, [frame(0.40, 'unknown', kps=3)] * 12)
    assert tr.observation(t)['observation_quality'] == 'occluded'


@pytest.mark.parametrize('fps', [5, 14])
def test_activity_stationary_vs_moving(fps):
    tr = PostureTracker(activity_sec=1.5)
    t = feed(tr, [frame(0.9, 'lying')] * (2 * fps), fps)
    assert tr.observation(t)['activity'] == 'stationary'
    tr = PostureTracker(activity_sec=1.5)
    step = 15 * 5 / fps                      # 초당 같은 속도로 이동
    frames = [frame(0.9, 'standing', kxy=[[10.0 * k + step * i, 5.0 * k] for k in range(17)])
              for i in range(2 * fps)]
    t = feed(tr, frames, fps)
    assert tr.observation(t)['activity'] == 'moving'
