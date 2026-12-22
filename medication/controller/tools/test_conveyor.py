"""컨베이어 단독 테스트 (RP5에서 conveyor_server.py가 돌고 있어야 함).

    python tools/test_conveyor.py status
    python tools/test_conveyor.py run 3            # 3초 돌리고 정지
    python tools/test_conveyor.py to-end           # D435i로 끝단 도착까지 (camera real 설정 필요)
    python tools/test_conveyor.py to-end --time    # 카메라 없이 time_based_run_s 만큼
옵션: --host 192.168.0.21 --port 9000 (기본은 devices.yaml)
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from adapters.conveyor_tcp import Link, TcpConveyor   # noqa: E402
from config import load_config                        # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["status", "run", "stop", "to-end"])
    ap.add_argument("seconds", nargs="?", type=float, default=2.0)
    ap.add_argument("--host")
    ap.add_argument("--port", type=int)
    ap.add_argument("--time", action="store_true", help="to-end에서 카메라 대신 시간으로")
    ap.add_argument("--config")
    a = ap.parse_args()
    cfg = load_config(a.config)
    ccfg = dict(cfg.get("conveyor", {}))
    if a.host:
        ccfg["host"] = a.host
    if a.port:
        ccfg["port"] = a.port
    host, port = ccfg.get("host"), int(ccfg.get("port", 9000))

    if a.cmd in ("status", "stop"):
        link = Link(host, port)
        print(link.cmd(a.cmd))
        link.close()
        return
    if a.cmd == "run":
        link = Link(host, port)
        try:
            print(link.cmd("start"))
            end = time.monotonic() + a.seconds
            while time.monotonic() < end:
                link.cmd("ping")
                time.sleep(0.1)
        finally:
            print(link.cmd("stop"))
            link.close()
        return

    camera = None
    if not a.time:
        from vision.d435i_hsv import D435iVision
        camera = D435iVision(cfg.get("camera", {}))
        r = camera.connect()
        print("camera:", r)
        if not r.ok:
            return
    conv = TcpConveyor(ccfg, arrival_fn=camera.is_present if camera else None)
    print("connect:", conv.connect())
    try:
        print("run_to_end:", conv.run_to_end(float(ccfg.get("run_timeout_s", 15))))
        if camera:
            print("check_end:", camera.check_end())
    finally:
        conv.stop()
        if camera:
            camera.close()


if __name__ == "__main__":
    main()
