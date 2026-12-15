"""약품 라인 장비 드라이버. 장비마다 Mock / Real 이 같은 메서드를 가진다.

  dobot     pick_to_conveyor(slot)            보관 슬롯 → 컨베이어 시작점
  conveyor  run(seconds) / stop() / status()   시작점 → 끝 지점
  camera    detect()                           컨베이어 끝 ROI 에서 색별 픽셀 수
  so_arm    pick(color) / place(destination)   컨베이어 끝 → 분류함

모든 드라이버: name, health() -> "ok" | "error" | "disconnected" | "unknown", close()
실패는 StepFailed(error_code) 로 알린다. error_code 는 서버 job-event 의 error 로 그대로 간다.
"""


class StepFailed(Exception):
    """단계 실패. args[0] = 서버로 보낼 error 코드"""


class ConfigMissing(Exception):
    """real 장비인데 설정(좌표·포트 등)이 비어 있음"""


def require(value, what):
    if value is None or value == "" or value == []:
        raise ConfigMissing(f"config.json 의 {what} 가 비어 있습니다 (tools/ 로 측정해서 채우세요)")
    return value
