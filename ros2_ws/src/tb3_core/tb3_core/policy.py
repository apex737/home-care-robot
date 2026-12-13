"""판단 정책: 관찰 요약 → 고정된 스킬 목록 중 하나. ROS 와 무관한 순수 파이썬 (CLAUDE.md '피지컬 AI 컨셉').

    finding = Finding(cfg)                      # 순찰 중 이상 후보 하나를 따라가는 관찰 기록
    finding.update(obs, now, robot_stopped_since, surface, zone)
    d = decide(finding.summary(now), cfg)       # → Decision(skill, reason)

로봇 코어(robot_node)는 Decision.skill 을 그대로 실행만 한다. 규칙을 바꾸거나, 나중에 애매한 경우만
LLM 에게 '같은 스킬 목록에서 고르게' 하려면 decide() 만 바꾸면 된다. 단 신고(report_emergency)는
규칙만으로 정하고 LLM 을 기다리지 않는다.

스킬 (고정 목록)
  continue_patrol   이상 없음, 순찰 계속
  stop_and_observe  멈춰서 본다 (이동 중 영상은 흔들리고 activity 를 못 잼)
  approach          멀면(approach_if_farther) 가까이 가서 본다 (멀면 사람이 작게 찍혀 키포인트 떨림이 커짐)
  keep_observing    관찰 계속
  reposition        다른 각도로 옮겨서 다시 본다 (능동 인지: 머리·발이 카메라 쪽인 누움은 정면에서 sitting/미확정)
  report_emergency  응급 시작 (emergency_started, source=robot_camera)
  dismiss           응급 아님 → 순찰 재개, 이 자리는 한동안 무시

경로 B 규칙 (step5.md)
  순찰 중: 누움 후보(프레임 lying·후보 비율) 또는 '바닥 위 sitting/unknown' 이면서 누워도 되는 구역 밖 → stop_and_observe
  관찰 중 (정지 후 settle_sec 지나서부터 판단)
    lying 확정 + 구역 안/가구 위 → dismiss
    lying 확정 + 바닥 + 10초 동안 키포인트 거의 불변(activity=stationary, 이어서) → report_emergency
    움직임은 괜찮음의 증거가 아니다 (12/13 설계 결정 12번: 넘어져서 의식은 있는데 못 일어나는 사람이 흔하다)
      바닥 누움을 처음 본 뒤 회복 없이 cannot_get_up_sec(60초) + 움직임을 봄 → report_emergency(suspected, lying_on_floor_cannot_get_up)
      (확정 시간 합계가 아니라 '처음 본 뒤 지난 시간': 버둥대면 누움 확정이 계속 끊긴다. 12/13 Gazebo B3: 80초 중 확정 11초)
      괜찮음의 증거는 '자세 회복': 이 시점에서 누움을 본 뒤 앉음·서 있음이 recover_sec 이어짐 → dismiss
      (같은 시점에서 누움 → 앉음 '변화'만 인정. 처음부터 앉음으로 보이면 머리·발 쪽 시점 오판일 수 있어 다시 보기)
      바닥에서 움직이는 걸 봤으면 관찰 상한을 lying_observe_timeout_sec 로 늘려 위 판단을 기다린다
      (activity 를 못 정하는 누움은 예전처럼 observe_timeout_sec 마다 다시 보기 → 마지막 판단)
    후보(0.30)는 보이는데 확정(0.55)이 안 됨 → '누움 아님'과 같이 세서 reposition
    서 있음 → dismiss / 사람 놓침 → reposition (최대 횟수 넘으면 dismiss)
    누움이 아닌 상태(sitting/unknown)가 이어짐 → reposition (최대 max_repositions 번) → 그래도 아니면 dismiss
    한 자리 관찰이 observe_timeout_sec 를 넘김(누움인데 정지 여부를 못 정함 등) → reposition
      → 다시 보기도 다 썼으면 아래 '마지막 판단'
  마지막 판단 (다시 보기를 다 쓰고도 결론이 안 남: 놓침·관찰 시간 초과·누움 아님 지속) — 12/13 결정
    원칙: 애매하면 suspected 로 알리고 관제가 등급으로 거른다 (신고 누락이 오신고보다 나쁨). 증거는 시점 누적(OR)
    바닥 누움 확정(0.55)이 시점을 합쳐 suspect_lying_sec 이상 → report_emergency(suspected)
    약한 누움 후보(0.30)만 → 서로 다른 시점 cand_views_min 곳 이상에서 각각 cand_view_min_sec 이상 잡혔으면 suspected
      (물체 오검출은 보통 한 각도에서만 잡힘). 아니면 dismiss
    단 서 있음·누워도 되는 구역·자세 회복은 dismiss
"""
import math
from dataclasses import dataclass

SKILLS = ('continue_patrol', 'stop_and_observe', 'approach', 'keep_observing', 'reposition', 'report_emergency',
          'dismiss')


@dataclass
class PolicyConfig:
    cand_conf: float = 0.30        # 순찰 중 '후보' 기준 (2단계: 후보 0.30 → 확정 0.55)
    cand_lying_ratio: float = 0.3
    settle_sec: float = 2.5        # 멈춘 뒤 이만큼은 판단 보류 (흔들린 프레임·activity 창이 비워질 때까지)
    observe_sec: float = 10.0      # 키포인트 불변 지속 시간 → 신고
    lost_sec: float = 3.0          # 사람을 이만큼 못 보면 놓침
    not_lying_sec: float = 4.0     # 누움이 아닌 상태가 이만큼 이어지면 다시 보기 / 포기
    standing_sec: float = 2.0
    max_repositions: int = 2
    approach_if_farther: float = 1.0   # 사람까지 이보다 멀면 다가가서 관찰
    max_jump: float = 0.5          # 관찰 중 사람 위치 추정이 이보다 튀면 무시 (m)
    observe_timeout_sec: float = 30.0  # 한 자리 관찰 상한 (멈춘 뒤부터, 로봇이 미끄러져 대기를 다시 해도 안 늘어남)
    moved_min_sec: float = 1.0     # activity=moving 이 이만큼 이어져야 '움직였다' (정지 시간을 처음부터 다시 셈)
    cannot_get_up_sec: float = 60.0    # 바닥 누움 확정 합계 → 움직여도 suspected (12/13 결정 12번)
    recover_sec: float = 3.0           # 누움을 본 뒤 앉음·서 있음이 이만큼 이어지면 자세 회복 → dismiss
    lying_observe_timeout_sec: float = 80.0  # 이 시점에서 바닥 누움을 봤을 때의 관찰 상한
    suspect_lying_sec: float = 10.0    # 마지막 판단: 바닥 누움 확정 시점 합계 → suspected (12/13 열린 질문: 값)
    cand_views_min: int = 2            # 마지막 판단: 약한 후보만 있을 때 필요한 시점 수
    cand_view_min_sec: float = 1.0     #   … 한 시점에서 후보로 잡힌 최소 시간 (한 프레임 튐 무시)


@dataclass
class Decision:
    skill: str
    reason: str
    severity: str = 'emergency'    # report_emergency 일 때만 의미 (suspected = 정지 여부 미확인)

    def __post_init__(self):
        if self.skill not in SKILLS:
            raise ValueError(self.skill)


class Finding:
    """이상 후보 하나에 대한 관찰 기록. 관찰 단계(멈춘 뒤)의 누적 시간들을 센다."""

    def __init__(self, cfg=None):
        self.cfg = cfg or PolicyConfig()
        self.phase = 'patrol'          # patrol / observing
        self.stopped_at = None
        self.observe_started = None    # 이 자리 관찰을 시작한 시각 (restart_settle 로 안 바뀜)
        self.repositions = 0
        self.lying_floor_total = 0.0   # 이 후보에서 '바닥 누움 확정'이었던 시간 합계 (자리를 옮겨도 누적)
        self.first_position = None     # 순찰 중 처음 추정한 사람 위치 (무시 목록용)
        self.view_dirs = []            # 관찰했던 방향들 (사람 → 로봇 각도, rad). 다시 보기는 이와 다른 방향을 고른다
        self.cand_view_sec = {}        # 시점(=repositions 번호) → 바닥 누움 후보로 잡힌 시간 (약한 증거 누적)
        self.lying_seen_view = False   # 지금 시점에서 바닥 누움 확정을 본 적 있음 (start_observing 에서만 초기화)
        self.others_near_seen = False  # 관찰 중 누운 사람 곁에 다른 사람이 있었음 (로그·기록용)
        self.floor_lying_first = None  # 바닥 누움 확정을 처음 본 시각 (자리를 옮겨도 유지)
        self.moved_ever = False        # 이 후보에서 움직임을 본 적 있음 (자리를 옮겨도 유지)
        self.reset_counters()
        self.obs = {}
        self.surface = 'unknown'
        self.zone = None
        self.position = None
        self.distance = None           # 로봇 → 사람 추정 거리 (m), 노드가 채움
        self.approached = False
        self.box_cut = False           # 사람 박스가 영상 아래 끝에 잘림 (가까이 서 있으면 다리가 잘려 자세 unknown)

    def reset_counters(self):
        self.still_sec = 0.0
        self.lying_sec = 0.0
        self.not_lying_sec = 0.0
        self.standing_sec = 0.0
        self.lost_sec = 0.0
        self.moved = False
        self.moving_sec = 0.0
        self.upright_sec = 0.0
        self._last_t = None

    def start_observing(self, now):
        """로봇이 멈췄거나(stop_and_observe) 다시 보기 지점에 도착했을 때."""
        self.phase = 'observing'
        self.stopped_at = now
        self.observe_started = now
        self.lying_seen_view = False
        self.reset_counters()

    def restart_settle(self, now):
        """관찰 중 로봇이 움직였다(오도메트리) → 흔들린 영상으로 판단하지 않게 대기부터 다시."""
        self.stopped_at = now
        self.reset_counters()

    def settled(self, now):
        return self.stopped_at is not None and now - self.stopped_at >= self.cfg.settle_sec

    def update(self, obs, now, ground=None):
        """ground: (surface, zone, position) — 이번 관찰에서 사람 박스로 계산했을 때만. None 이면 이전 값 유지."""
        self.obs = obs or {}
        if ground is not None and self._accept_ground(ground):
            self.surface, self.zone, self.position = ground[:3]
            self.box_cut = ground[3] if len(ground) > 3 else False
            if self.first_position is None:
                self.first_position = self.position
        dt = 0.0 if self._last_t is None else max(0.0, min(now - self._last_t, 1.0))
        self._last_t = now
        if self.phase != 'observing' or not self.settled(now):
            return
        o = self.obs
        floor_ok = self.surface != 'furniture' and not self.zone
        lying_hint = o.get('lying_confirmed') or (o.get('cand_lying_ratio') or 0.0) >= self.cfg.cand_lying_ratio
        if o.get('candidate') and lying_hint and floor_ok:
            self.cand_view_sec[self.repositions] = self.cand_view_sec.get(self.repositions, 0.0) + dt
        if not o.get('detected'):
            if o.get('candidate'):
                # 후보(conf 0.30 이상)는 보이는데 확정(0.55)이 안 됨 = 이 각도에선 불확실 → 다시 보기 대상
                # (머리·발이 카메라 쪽인 누움이 정면에서 이렇게 보임)
                self.lost_sec = 0.0
                self.not_lying_sec += dt
            else:
                self.lost_sec += dt
            return
        self.lost_sec = 0.0
        # 움직임은 자세와 상관없이 센다 (움직이면 자세 판정도 흔들려 lying 확정이 잠깐 풀린다)
        act = o.get('activity')
        if act == 'moving':
            self.moving_sec += dt
            if self.moving_sec >= self.cfg.moved_min_sec:
                self.moved = True
                self.moved_ever = True
                self.still_sec = 0.0       # '10초 정지'는 이어서 세야 한다 (움직였다 멈추면 처음부터)
        elif act == 'stationary':
            self.moving_sec = 0.0
        if o.get('others_near'):
            self.others_near_seen = True
        if o.get('lying_confirmed'):
            self.lying_sec += dt
            self.not_lying_sec = 0.0
            self.upright_sec = 0.0
            if self.surface != 'furniture' and not self.zone:
                self.lying_floor_total += dt
                self.lying_seen_view = True
                if self.floor_lying_first is None:
                    self.floor_lying_first = now
            if act == 'stationary':
                self.still_sec += dt
        else:
            self.not_lying_sec += dt
            self.upright_sec = self.upright_sec + dt if o.get('posture') in ('sitting', 'standing') else 0.0
        self.standing_sec = self.standing_sec + dt if o.get('posture') == 'standing' else 0.0

    def _accept_ground(self, ground):
        """관찰 단계에서는 확정 검출(conf 0.55)이면서 기존 위치에서 max_jump 이내인 추정만 받는다.
        (다른 각도에서 본 후보 박스·오검출이 사람 위치를 엉뚱한 곳으로 덮어써서, 다시 보기 지점이 틀어진 적 있음)"""
        if self.phase == 'patrol':
            return True
        if not self.obs.get('detected'):
            return False
        pos = ground[2]
        if pos is None or self.position is None:
            return True
        return math.hypot(pos[0] - self.position[0], pos[1] - self.position[1]) <= self.cfg.max_jump

    def summary(self, now):
        """판단 정책 입력 (관찰 요약 JSON). LLM 확장 시에도 이 dict 를 그대로 넘긴다."""
        o = self.obs
        return {
            'phase': self.phase,
            'settled': self.settled(now),
            'detected': o.get('detected'),
            'candidate': bool(o.get('candidate')),
            'posture': o.get('posture', 'unknown'),
            'frame_posture': o.get('frame_posture'),
            'frame_conf': o.get('frame_conf') or 0.0,
            'lying_confirmed': bool(o.get('lying_confirmed')),
            'cand_lying_ratio': o.get('cand_lying_ratio') or 0.0,
            'activity': o.get('activity', 'unknown'),
            'observation_quality': o.get('observation_quality', 'unavailable'),
            'surface': self.surface,
            'zone': self.zone,
            'box_cut': self.box_cut,
            'distance': None if self.distance is None else round(self.distance, 2),
            'approached': self.approached,
            'still_sec': round(self.still_sec, 1),
            'lying_sec': round(self.lying_sec, 1),
            'not_lying_sec': round(self.not_lying_sec, 1),
            'standing_sec': round(self.standing_sec, 1),
            'lost_sec': round(self.lost_sec, 1),
            'moved': self.moved,
            'upright_sec': round(self.upright_sec, 1),
            'lying_seen_view': self.lying_seen_view,
            'others_near': bool(o.get('others_near')) or self.others_near_seen,
            'repositions': self.repositions,
            'observe_elapsed': 0.0 if self.observe_started is None else round(now - self.observe_started, 1),
            'lying_floor_total': round(self.lying_floor_total, 1),
            'floor_lying_elapsed': 0.0 if self.floor_lying_first is None else round(now - self.floor_lying_first, 1),
            'moved_ever': self.moved_ever,
            'cand_floor_views': sum(1 for v in self.cand_view_sec.values() if v >= self.cfg.cand_view_min_sec),
        }


def final_call(s, cfg, why):
    """다시 보기를 다 쓰고도 결론이 안 났을 때: 시점 누적 증거가 있으면 suspected 신고, 없으면 dismiss."""
    if s.get('lying_floor_total', 0.0) >= cfg.suspect_lying_sec:
        return Decision('report_emergency', f'lying_on_floor_unconfirmed({why})', severity='suspected')
    if s.get('cand_floor_views', 0) >= cfg.cand_views_min:
        return Decision('report_emergency', f'lying_candidate_multi_view({why})', severity='suspected')
    return Decision('dismiss', why)


def decide(s, cfg=None):
    cfg = cfg or PolicyConfig()
    if s['phase'] == 'patrol':
        if s['observation_quality'] == 'unavailable':
            return Decision('continue_patrol', 'no_camera')
        # 지금 프레임에 사람 후보가 보일 때만 (지난 2초의 비율만 남은 경우 멈춰 봐야 '놓침'으로 끝남)
        visible_now = s['frame_conf'] >= cfg.cand_conf
        lying_hint = visible_now and (s['lying_confirmed'] or s['cand_lying_ratio'] >= cfg.cand_lying_ratio or
                                      s['frame_posture'] == 'lying')
        # 머리·발이 카메라 쪽 누움은 정면에서 sitting/unknown 으로 보임 → 멈춰서 다시 볼 후보.
        # 단 박스가 화면 아래에 잘렸으면(가까이 선 사람의 다리가 잘림) 제외
        floor_unclear = (visible_now and bool(s['detected']) and s['posture'] in ('sitting', 'unknown') and
                         s['surface'] == 'floor' and not s.get('box_cut'))
        if not (lying_hint or floor_unclear):
            return Decision('continue_patrol', 'nothing_suspicious')
        if s['surface'] == 'furniture' or s['zone']:
            return Decision('continue_patrol', 'lying_allowed_zone')
        why = 'lying_candidate' if lying_hint else 'unclear_posture_on_floor'
        if s.get('distance') is not None and s['distance'] > cfg.approach_if_farther:
            return Decision('approach', why + '_far')
        return Decision('stop_and_observe', why)

    # observing
    if not s['settled']:
        return Decision('keep_observing', 'settling')
    if s['lost_sec'] >= cfg.lost_sec:
        # 주행 중엔 후보로 봤는데 멈춘 자리에선 안 보임 = 이 각도에선 못 잡는 자세일 수 있음
        # (머리·발이 카메라 쪽 누움은 정면에서 미발견) → 다른 각도에서 다시 보기, 횟수를 넘기면 포기
        if s['repositions'] < cfg.max_repositions:
            return Decision('reposition', 'lost_change_viewpoint')
        return final_call(s, cfg, 'person_lost')
    seen = s.get('lying_seen_view', False)
    if seen and s.get('upright_sec', 0.0) >= cfg.recover_sec:
        return Decision('dismiss', 'posture_recovered')
    floor_lying = s['lying_confirmed'] and s['surface'] != 'furniture' and not s['zone']
    if floor_lying and s['still_sec'] >= cfg.observe_sec:
        return Decision('report_emergency', 'lying_on_floor_still')
    moving_on_floor = seen and s['moved']
    if s.get('moved_ever') and s.get('floor_lying_elapsed', 0.0) >= cfg.cannot_get_up_sec:
        return Decision('report_emergency', 'lying_on_floor_cannot_get_up', severity='suspected')
    # 움직이는 걸 봤으면 시점을 바꿔도 정지는 안 나온다 → 이 자리에서 회복·60초를 기다린다.
    # 정지 여부를 못 정하는 경우(activity unknown)는 예전처럼 30초마다 다시 보기 (다른 시점에서 정지 확인 → emergency)
    limit = cfg.lying_observe_timeout_sec if moving_on_floor else cfg.observe_timeout_sec
    if s.get('observe_elapsed', 0.0) >= limit:
        # 한 자리에서 너무 오래 결론을 못 냄 (누움은 보이는데 정지 여부 미확인, 검출이 끊김 등) → 시점 바꾸기
        if s['repositions'] < cfg.max_repositions:
            return Decision('reposition', 'observe_timeout_change_viewpoint')
        return final_call(s, cfg, 'observe_timeout')
    if s['lying_confirmed']:
        if s['surface'] == 'furniture' or s['zone']:
            return Decision('dismiss', 'lying_allowed_zone')
        if s['still_sec'] >= cfg.observe_sec:
            return Decision('report_emergency', 'lying_on_floor_still')
        return Decision('keep_observing', 'lying_watch_stillness')
    if moving_on_floor:
        # 바닥에서 움직이던 사람: 일어나는 중(unknown)·잠깐 서 있음은 자세 회복(recover_sec)이나 관찰 상한으로 정한다
        return Decision('keep_observing', 'lying_seen_watch_recovery')
    if s['standing_sec'] >= cfg.standing_sec and not seen:
        # 누움을 본 자리에서 일어선 것은 '자세 회복'(recover_sec)으로 따로 판단
        return Decision('dismiss', 'standing')
    if s['not_lying_sec'] >= cfg.not_lying_sec:
        if s['repositions'] < cfg.max_repositions:
            return Decision('reposition', 'posture_unclear_change_viewpoint')
        return final_call(s, cfg, 'not_lying_after_repositions')
    return Decision('keep_observing', 'waiting_posture')
