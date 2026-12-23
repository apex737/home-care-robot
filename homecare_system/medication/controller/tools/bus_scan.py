"""SO-ARM 모터 버스 스캔 — ping만 보낸다 (모터에 아무것도 쓰지 않음).

    python tools/bus_scan.py                    # devices.yaml soarm.port, 여러 통신 속도 × ID 0~20
    python tools/bus_scan.py --port /dev/ttyACM0 --ids 0-253

찾은 모터마다 통신 속도, ID, 모델 번호, 전압을 보여 준다.
  - 아무것도 없음: 12V 전원 / 보드 → 첫 모터 케이블 / 보드 점퍼 / USB 포트(데이터 케이블인지)
  - 1Mbps가 아닌 속도나 1~6이 아닌 ID로 나옴: 이 팔은 다른 설정으로 맞춰져 있음 → 결과를 보고 판단
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import load_config   # noqa: E402

BAUDS = [1_000_000, 500_000, 250_000, 128_000, 115_200, 76_800, 57_600, 38_400]


def ids(spec):
    a, _, b = spec.partition("-")
    return range(int(a), int(b or a) + 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--ids", default="0-20")
    a = ap.parse_args()
    import scservo_sdk as scs

    from soarm_lib.feetech_bus import _patched_set_packet_timeout

    port = a.port or load_config().get("soarm", {}).get("port")
    if not port or port == "auto":
        print("--port 를 주세요")
        return 1
    ph = scs.PortHandler(port)
    ph.setPacketTimeout = _patched_set_packet_timeout.__get__(ph, scs.PortHandler)
    pk = scs.PacketHandler(0)
    if not ph.openPort():
        print(f"포트를 열 수 없음: {port} (권한: sudo chmod 666 /dev/ttyACM0, 또는 다른 프로그램이 사용 중)")
        return 1
    found = []
    try:
        for baud in BAUDS:
            ph.setBaudRate(baud)
            ph.setPacketTimeoutMillis(30)
            hit = []
            for i in ids(a.ids):
                model, comm, err = pk.ping(ph, i)
                if comm == scs.COMM_SUCCESS:
                    v, c2, _ = pk.read1ByteTxRx(ph, i, 62)          # Present_Voltage (0.1V)
                    hit.append((i, model, v / 10 if c2 == scs.COMM_SUCCESS else None))
            print(f"{baud:>9} bps: " + (", ".join(f"ID{i}(모델 {m}, {v}V)" for i, m, v in hit) if hit else "없음"))
            found += [(baud, *h) for h in hit]
    finally:
        ph.closePort()
    if not found:
        print("\n모터가 하나도 응답하지 않음 → 12V 전원(어댑터 LED), 보드→첫 모터 케이블, "
              "보드 점퍼, USB가 데이터 케이블인지 확인")
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
