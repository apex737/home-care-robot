"""job 하나를 실행한다: 품목·개수마다 약 1개씩 picking → conveying → arrived → placing, 끝나면 done.

- 단계마다 started / completed(또는 failed) 보고. 보고가 서버에 들어가야 다음 물리 동작으로 넘어간다.
- 물리 동작이 실패하면 다시 시도하지 않는다: 정지 → failed 보고 → 제어기는 error 상태 (사람이 확인 후 리셋).
- abort: 진행 중인 동작은 끝까지 하고, 다음 동작 전에 멈춰 aborted로 보고한다.
- Dobot은 robot_dock_ready == true를 받은 직후에만 바구니 쪽으로 움직인다 (마지막 응답이 5초보다 오래됐으면 새로 확인).
"""
from __future__ import annotations

import logging
import time

log = logging.getLogger(__name__)

DOCK_FRESH_S = 5.0


class JobFailed(Exception):
    def __init__(self, step, device, code, message, detail=None, item=None, unit=None, status="failed"):
        super().__init__(f"{step}/{device}: {code} {message}")
        self.step, self.device, self.code, self.message = step, device, code, message
        self.detail = detail or {}
        self.item, self.unit, self.status = item, unit, status


class Aborted(Exception):
    pass


def validate_job(job, slots):
    problems = []
    if job.get("command") != "prepare_medication":
        problems.append(f"command가 prepare_medication이 아님: {job.get('command')}")
    if job.get("destination") not in (None, "robot_basket"):
        problems.append(f"destination 미지원: {job.get('destination')}")
    items = job.get("items")
    if not isinstance(items, list) or not items:
        problems.append("items가 비어 있음")
    else:
        for i, it in enumerate(items):
            q = it.get("quantity", 1)
            if not isinstance(q, int) or q < 1:
                problems.append(f"items[{i}].quantity가 1 이상 정수가 아님: {q}")
            if not it.get("medication_id"):
                problems.append(f"items[{i}].medication_id 없음")
            if slots and it.get("storage_slot") not in slots:
                problems.append(f"items[{i}].storage_slot '{it.get('storage_slot')}'의 집기 자세 없음 (있는 슬롯: {slots})")
    return problems


class JobRunner:
    def __init__(self, devices, link, reporter, cfg, set_state, stop_event):
        """
        devices: adapters.factory.Devices
        link: dock_ready(max_age_s) -> bool | None, abort_requested(job_id) -> bool
        reporter: api_client.EventReporter
        set_state: callable("running" / "waiting_robot")
        """
        self.d = devices
        self.link = link
        self.r = reporter
        self.cfg = cfg
        self.set_state = set_state
        self.stop_event = stop_event
        self.timeouts = {
            "conveyor": float(cfg.get("conveyor", {}).get("run_timeout_s", 15)),
            "robot_wait": float(cfg.get("robot_wait_timeout_s", 120)),
        }

    # ------------------------------------------------------------------ 실행
    def run(self, job):
        """성공하면 (True, None), 실패·중단이면 (False, 이유). 예외를 밖으로 던지지 않는다."""
        job_id = job["job_id"]
        problems = validate_job(job, self.d.soarm.slots())
        if problems:
            self.r.report("picking", "soarm", "failed", 0, 0,
                          error={"code": "invalid_job", "message": "; ".join(problems)})
            return False, "invalid_job"
        try:
            for i, item in enumerate(job["items"]):
                for u in range(int(item.get("quantity", 1))):
                    self._one_unit(job_id, i, u, item)
            self.r.report("done", None, "completed", detail={
                "units": sum(int(it.get("quantity", 1)) for it in job["items"])})
            return True, None
        except JobFailed as f:
            log.error("job %s 실패: %s", job_id, f)
            self.r.report(f.step, f.device, f.status, f.item, f.unit, detail=f.detail,
                          error={"code": f.code, "message": f.message})
            return False, f.code

    def _one_unit(self, job_id, i, u, item):
        slot, med = item["storage_slot"], item["medication_id"]
        log.info("=== item %d / unit %d: %s (%s) ===", i, u, med, slot)

        # 1) picking — SO-ARM: 블록을 찾아(손목 카메라) 집어 컨베이어 시작점에 놓고 복귀
        self._check_abort(job_id, "picking", "soarm", i, u)
        self.r.report("picking", "soarm", "started", i, u, detail={"storage_slot": slot})
        t0 = time.monotonic()
        self._do(self.d.soarm.pick_from_slot(slot, med), "picking", "soarm", i, u)
        self._do(self.d.soarm.place_on_conveyor(), "picking", "soarm", i, u)
        self.r.report("picking", "soarm", "completed", i, u, detail={"seconds": round(time.monotonic() - t0, 1)})

        # 2) conveying — 시작점 → 끝단
        self._check_abort(job_id, "conveying", "conveyor", i, u)
        self.r.report("conveying", "conveyor", "started", i, u)
        t0 = time.monotonic()
        self._do(self.d.conveyor.run_to_end(self.timeouts["conveyor"]), "conveying", "conveyor", i, u)
        self.r.report("conveying", "conveyor", "completed", i, u, detail={"seconds": round(time.monotonic() - t0, 1)})

        # 3) arrived — D435i로 도착·종류 확인
        self._check_abort(job_id, "arrived", "camera", i, u)
        self.r.report("arrived", "camera", "started", i, u)
        try:
            res = self.d.camera.check_end()
        except Exception as e:  # noqa: BLE001
            raise JobFailed("arrived", "camera", "arrival_not_detected", f"카메라 오류: {e}", item=i, unit=u)
        detail = {"detected_medication_id": res.get("medication_id"), "confidence": res.get("confidence", 0.0)}
        if not res.get("present"):
            raise JobFailed("arrived", "camera", "arrival_not_detected", "끝단에 약이 보이지 않음", detail, i, u)
        if res.get("medication_id") != med:
            raise JobFailed("arrived", "camera", "wrong_medication",
                            f"기대 {med}, 판별 {res.get('medication_id')}", detail, i, u)
        self.r.report("arrived", "camera", "completed", i, u, detail=detail)

        # 4) placing — 터틀봇 적재 가능 확인 → Dobot 집기 → (다시 확인) → 바구니에 놓기
        self._check_abort(job_id, "placing", "dobot", i, u)
        self._wait_dock(i, u)
        self.r.report("placing", "dobot", "started", i, u)
        t0 = time.monotonic()
        self._do(self.d.dobot.pick_from_conveyor_end(), "placing", "dobot", i, u)
        self._verify_dobot_took_it(i, u)
        if self.link.dock_ready(DOCK_FRESH_S) is not True:
            # 약을 흡착한 채 컨베이어 위에서 멈춰 있다 (흡착은 유지). 사람이 확인.
            raise JobFailed("placing", "dobot", "robot_not_ready",
                            "Dobot이 집은 뒤 바구니로 가기 직전 터틀봇 적재 불가로 바뀜 — 약은 Dobot이 들고 있음", item=i, unit=u)
        self._do(self.d.dobot.place_into_robot_basket(), "placing", "dobot", i, u)
        self.r.report("placing", "dobot", "completed", i, u, detail={"seconds": round(time.monotonic() - t0, 1)})

    # ------------------------------------------------------------------ 도우미
    def _do(self, result, step, device, i, u):
        if not result.ok:
            raise JobFailed(step, device, result.error_code or f"{device}_error", result.message,
                            result.detail, i, u)
        return result

    def _check_abort(self, job_id, next_step, device, i, u):
        if self.stop_event.is_set():
            raise JobFailed(next_step, device, "controller_stopped", "제어기 종료 요청", item=i, unit=u, status="aborted")
        if self.link.abort_requested(job_id):
            raise JobFailed(next_step, device, "aborted", "관제에서 작업 중단", item=i, unit=u, status="aborted")

    def _wait_dock(self, i, u):
        """약을 컨베이어 끝단에 둔 채 waiting_robot으로 기다린다. 약을 들고 기다리지 않는다."""
        if self.link.dock_ready(DOCK_FRESH_S) is True:
            return
        log.info("터틀봇 적재 위치 대기 (최대 %.0fs)", self.timeouts["robot_wait"])
        self.set_state("waiting_robot")
        deadline = time.monotonic() + self.timeouts["robot_wait"]
        try:
            while time.monotonic() < deadline:
                if self.stop_event.wait(0.5):
                    raise JobFailed("placing", "dobot", "controller_stopped", "제어기 종료 요청", item=i, unit=u,
                                    status="aborted")
                if self.link.abort_requested(self.r.job_id):
                    raise JobFailed("placing", "dobot", "aborted", "관제에서 작업 중단", item=i, unit=u, status="aborted")
                if self.link.dock_ready(DOCK_FRESH_S) is True:
                    return
        finally:
            self.set_state("running")
        raise JobFailed("placing", "dobot", "robot_not_ready",
                        f"{self.timeouts['robot_wait']:.0f}초 안에 터틀봇이 적재 위치에 오지 않음 — 약은 컨베이어 끝단에 있음",
                        item=i, unit=u)

    def _verify_dobot_took_it(self, i, u):
        """흡착은 실제로 잡았는지 알 수 없다 → 집은 뒤 D435i로 끝단이 비었는지 본다 (판단 불가면 통과)."""
        if not self.cfg.get("verify_dobot_pick_with_camera", True):
            return
        seen = []
        for _ in range(3):
            v = self.d.camera.is_present()
            if v is None:
                return
            seen.append(v)
            time.sleep(0.1)
        if all(seen):
            r = self.d.dobot.release()      # 12/22: 빈 컵으로 펌프가 계속 돌지 않게 흡착 끔 (약은 끝단에 그대로)
            if not r.ok:
                log.warning("집기 실패 뒤 흡착 끄기 실패: %s", r.message)
            raise JobFailed("placing", "dobot", "dobot_grasp_failed",
                            "Dobot이 들어 올린 뒤에도 끝단에 약이 보임 (흡착 실패, 흡착은 끔)", item=i, unit=u)
