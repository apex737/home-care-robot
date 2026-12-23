"""장비 어댑터 공통 인터페이스.

규칙 (약품 제어기 문서):
  - 모든 동작 메서드는 끝날 때까지 블록하고, 예외를 밖으로 던지지 않고 ActionResult(ok=False)로 돌려준다.
  - status()는 "ok" / "error" / "unknown". heartbeat 스레드가 2초마다 부르므로 장비 통신 없이 캐시된 값만 돌려준다.
  - stop()은 다른 스레드에서 동작 중에 불러도 된다.
"""
from __future__ import annotations

import functools
import logging
import traceback
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


@dataclass
class ActionResult:
    ok: bool
    error_code: str | None = None   # 예: "soarm_grasp_failed"
    message: str = ""
    detail: dict = field(default_factory=dict)   # 단계 보고의 detail에 그대로 실림 (선택)


def ok(message="", **detail):
    return ActionResult(True, None, message, detail)


def fail(code, message="", **detail):
    return ActionResult(False, code, message, detail)


def guarded(error_code):
    """메서드에서 나온 예외를 ActionResult(ok=False, error_code)로 바꾼다."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(self, *args, **kwargs):
            try:
                return fn(self, *args, **kwargs)
            except Exception as e:  # noqa: BLE001 — 어댑터 밖으로 예외를 내보내지 않는 것이 계약
                log.error("%s.%s 예외: %s\n%s", type(self).__name__, fn.__name__, e, traceback.format_exc())
                self._state = "error"
                return fail(error_code, f"{type(e).__name__}: {e}")
        return wrapper
    return deco


class Device:
    """status()용 캐시 상태를 가진 공통 부모."""
    _state = "unknown"

    def status(self) -> str:
        return self._state

    def close(self) -> None:
        pass


class SoArmAdapter(Device):
    def connect(self) -> ActionResult: raise NotImplementedError
    def home(self) -> ActionResult: raise NotImplementedError
    def pick_from_slot(self, slot: str, medication_id: str | None = None) -> ActionResult:   # 집고 들어 올린 상태까지
        raise NotImplementedError
    def place_on_conveyor(self) -> ActionResult: raise NotImplementedError          # 놓고 홈 복귀까지
    def stop(self) -> None: raise NotImplementedError
    def slots(self) -> list[str]: return []


class ConveyorAdapter(Device):
    def connect(self) -> ActionResult: raise NotImplementedError
    def run_to_end(self, timeout_s: float) -> ActionResult: raise NotImplementedError
    def stop(self) -> None: raise NotImplementedError


class VisionAdapter(Device):
    def connect(self) -> ActionResult: raise NotImplementedError

    def check_end(self) -> dict:
        """{"present": bool, "medication_id": str | None, "confidence": float}"""
        raise NotImplementedError

    def is_present(self) -> bool | None:
        """끝단에 무언가 있는지 빠르게 1프레임으로 (컨베이어 정지용). 판단 불가면 None."""
        return None


class DobotAdapter(Device):
    def connect(self) -> ActionResult: raise NotImplementedError
    def home(self) -> ActionResult: raise NotImplementedError
    def pick_from_conveyor_end(self, offset_mm=(0.0, 0.0)) -> ActionResult:   # offset: 재시도 때 (dx, dy) mm
        raise NotImplementedError
    def place_into_robot_basket(self) -> ActionResult: raise NotImplementedError    # 놓고 홈 복귀까지

    def release(self) -> ActionResult:          # 흡착 끄기 / 집게 열기 (집기 실패 뒤). 기본: 할 일 없음
        return ok("release: 할 일 없음")
    def stop(self) -> None: raise NotImplementedError
