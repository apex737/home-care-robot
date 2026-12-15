"""약품 라인 한 사이클 = 장비 4개를 순서대로 부르는 곳. 서버 통신은 모른다.

  picking    Dobot: 보관 슬롯 → 컨베이어 시작점
  conveying  컨베이어: 시작점 → 끝 지점 (run_seconds)
  arrived    D435i: 끝 지점에 약이 있고, 기대한 색인지
  placing    SO-ARM: 끝 지점에서 집어 → 분류함

장비마다 mock / real 을 따로 고르므로, 21일에 하나씩 실물로 바꿔 가며 전체 흐름을 돌려 볼 수 있다.
"""
from . import StepFailed
from . import camera as cam_mod
from . import conveyor as conv_mod
from . import dobot as dobot_mod
from . import so_arm as arm_mod


class Station:
    def __init__(self, cfg, speed=1.0, log=print):
        self.log = log
        kinds = cfg.get("drivers", {})
        self.meds = cfg.get("medications", {})
        self.fail_at = None     # 테스트용: 다음에 실행되는 이 단계를 실패시킴
        self.dobot = dobot_mod.create(kinds.get("dobot", "mock"), cfg.get("dobot", {}), speed, log)
        self.conveyor = conv_mod.create(kinds.get("conveyor", "mock"), cfg.get("conveyor", {}), speed, log)
        self.camera = cam_mod.create(kinds.get("camera", "mock"), cfg.get("camera", {}), speed, log)
        self.so_arm = arm_mod.create(kinds.get("so_arm", "mock"), cfg.get("so_arm", {}), speed, log)

    @property
    def adapter(self):
        """서버에 보고할 어댑터 이름: 전부 mock 이면 mock, 하나라도 실물이면 real"""
        parts = (self.dobot, self.conveyor, self.camera, self.so_arm)
        return "real" if any(p.name == "real" for p in parts) else "mock"

    def devices(self):
        return {"dobot": self.dobot.health(), "conveyor": self.conveyor.health(),
                "camera": self.camera.health(), "so_arm": self.so_arm.health()}

    def color_of(self, medication_id):
        c = (self.meds.get(medication_id) or {}).get("color")
        if not c:
            raise StepFailed(f"unknown_medication:{medication_id}")
        return c

    def _test_fail(self, step, error):
        if self.fail_at == step:
            self.fail_at = None
            raise StepFailed(error)

    # ------------------------------------------------------------ 단계
    def pick(self, slot, medication_id):
        self._test_fail("picking", "grip_failed")
        self.dobot.pick_to_conveyor(slot)

    def convey(self):
        self._test_fail("conveying", "conveyor_stalled")
        self.conveyor.transport()

    def check_arrival(self, medication_id):
        """반환: job-event detail. 도착 안 함 / 다른 약이면 StepFailed"""
        self._test_fail("arrived", "not_arrived")
        expect = self.color_of(medication_id)
        if hasattr(self.camera, "expect"):
            self.camera.expect = expect
        r = self.camera.detect()
        detail = {"expected_color": expect, "detected_color": r["color"], "counts": r["counts"],
                  "match": r["color"] == expect}
        if r["color"] is None:
            raise StepFailed("not_arrived")
        if r["color"] != expect:
            raise StepFailed(f"wrong_medication:{r['color']}")
        detail["detected_medication_id"] = medication_id
        return detail

    def place(self, medication_id, destination):
        self._test_fail("placing", "place_failed")
        self.so_arm.pick(self.color_of(medication_id))
        self.so_arm.place(destination)

    def safe_stop(self):
        """실패·종료 시: 컨베이어부터 멈춘다"""
        self.conveyor.stop()

    def close(self):
        for d in (self.conveyor, self.dobot, self.camera, self.so_arm):
            try:
                d.close()
            except Exception:
                pass
