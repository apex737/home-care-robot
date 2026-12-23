"""설정에 따라 장비 어댑터 4개를 만든다. 장비마다 mock / real을 따로 고를 수 있다.

real 어댑터는 필요할 때만 import한다 (SO-ARM이 없는 날 scservo_sdk가 없어도, 카메라가 없을 때 pyrealsense2가 없어도 됨).
"""
from __future__ import annotations

from config import adapter_kind

from .mock import MockConveyor, MockDobot, MockSoArm, MockVision, MockWorld


class Devices:
    def __init__(self, soarm, conveyor, camera, dobot, kinds):
        self.soarm, self.conveyor, self.camera, self.dobot = soarm, conveyor, camera, dobot
        self.kinds = kinds

    def all(self):
        return {"soarm": self.soarm, "conveyor": self.conveyor, "camera": self.camera, "dobot": self.dobot}

    def statuses(self):
        out = {}
        for name, dev in self.all().items():
            try:
                out[name] = dev.status()
            except Exception:  # noqa: BLE001
                out[name] = "error"
        return out

    def stop_all(self):
        for dev in self.all().values():
            try:
                if hasattr(dev, "stop"):
                    dev.stop()
            except Exception:  # noqa: BLE001
                pass

    def close_all(self):
        for dev in self.all().values():
            try:
                dev.close()
            except Exception:  # noqa: BLE001
                pass


def build(cfg):
    world = MockWorld(cfg.get("mock"))
    kinds = {d: adapter_kind(cfg, d) for d in ("soarm", "conveyor", "camera", "dobot")}
    sim = {d for d, k in kinds.items() if k == "robodk"}
    if sim:
        from . import robodk_sim as R
        rcfg = cfg.get("robodk", {})
        made = {"soarm": R.SimSoArm, "conveyor": R.SimConveyor, "camera": R.SimVision, "dobot": R.SimDobot}
        sims = {d: made[d](rcfg) for d in sim}
    else:
        sims = {}

    if "camera" in sims:
        camera = sims["camera"]
    elif kinds["camera"] == "real":
        from vision.d435i_hsv import D435iVision
        camera = D435iVision(cfg.get("camera", {}))
    else:
        camera = MockVision(world)

    if "conveyor" in sims:
        conveyor = sims["conveyor"]
    elif kinds["conveyor"] == "real":
        from .conveyor_tcp import TcpConveyor
        ccfg = cfg.get("conveyor", {})
        # 끝단 도착은 D435i로 판단 (실제 카메라일 때만). 아니면 시간 기반 정지.
        arrival = camera.is_present if (kinds["camera"] == "real" and ccfg.get("stop_on_camera", True)) else None
        conveyor = TcpConveyor(ccfg, arrival_fn=arrival)
    else:
        conveyor = MockConveyor(world)

    if "dobot" in sims:
        dobot = sims["dobot"]
    elif kinds["dobot"] == "real":
        from .dobot_real import RealDobot
        dobot = RealDobot(cfg.get("dobot", {}))
    else:
        dobot = MockDobot(world)

    if "soarm" in sims:
        soarm = sims["soarm"]
    elif kinds["soarm"] == "real":
        scfg = cfg.get("soarm", {})
        if scfg.get("mode", "wrist") == "wrist":            # 손목 카메라로 블록 찾기
            from .soarm_wrist import WristSoArm
            soarm = WristSoArm(scfg)
        else:                                                # fixed: 저장한 슬롯 자세 재생
            from .soarm_real import RealSoArm
            soarm = RealSoArm(scfg)
    else:
        soarm = MockSoArm(world)

    return Devices(soarm, conveyor, camera, dobot, kinds)
