#!/usr/bin/env python3
"""
D435i 컨베이어 끝 영역(ROI) 잡기 + 색 판별 확인. SSH 에서도 되게 화면 대신 사진 파일로 보여 준다.

    python3 tools/hsv_tune.py snap                         # 전체 사진 저장 → tools/logs/snap.png 에서 ROI 좌표 확인
    python3 tools/hsv_tune.py roi 250 180 420 330 --save   # ROI 지정 → config.json 의 camera.roi 에 저장
    python3 tools/hsv_tune.py check                        # 약을 끝 지점에 두고: 색별 픽셀 수·판별 결과
    python3 tools/hsv_tune.py check --source 0             # D435i 없이 노트북 카메라로

check 결과의 가장 큰 값이 min_pixels(기본 400)보다 충분히 커야 하고, 약이 없을 때는 모두 작아야 한다.
색이 잘 안 잡히면 drivers/camera.py 의 COLOR_RANGES 를 조정한다(so101-mobile-pick 과 같은 값에서 출발).
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from drivers.camera import COLOR_RANGES, RealCamera, count_colors, judge  # noqa: E402

LOGS = os.path.join(HERE, "tools", "logs")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--source", help="realsense 또는 카메라 번호(0, 1 …)")
    ap.add_argument("--save", action="store_true")
    ap.add_argument("cmd", choices=["snap", "roi", "check"])
    ap.add_argument("box", nargs="*", type=int, help="roi: x1 y1 x2 y2")
    a = ap.parse_args()

    import cv2
    with open(a.config, encoding="utf-8") as f:
        cfg = json.load(f)
    cam_cfg = dict(cfg.get("camera", {}))
    if a.source:
        cam_cfg["source"] = a.source
    roi = a.box if a.cmd == "roi" else cam_cfg.get("roi")
    if a.cmd == "roi" and len(a.box) != 4:
        sys.exit("roi 는 x1 y1 x2 y2 네 숫자")
    cam_cfg["roi"] = roi or [0, 0, int(cam_cfg.get("width", 640)), int(cam_cfg.get("height", 480))]
    cam = RealCamera(cam_cfg, log=lambda t, m: print(f"[{t}] {m}"))
    os.makedirs(LOGS, exist_ok=True)
    try:
        img = cam.frame()
        shown = img.copy()
        x1, y1, x2, y2 = cam_cfg["roi"]
        cv2.rectangle(shown, (x1, y1), (x2, y2), (0, 255, 0), 2)
        path = os.path.join(LOGS, f"{a.cmd}.png")
        cv2.imwrite(path, shown)
        print(f"[사진] {path} (초록 상자 = ROI, 이미지 크기 {img.shape[1]}x{img.shape[0]})")
        if a.cmd in ("roi", "check"):
            counts = count_colors(img, cam_cfg["roi"])
            print("  색별 픽셀:", ", ".join(f"{c} {counts[c]}" for c in COLOR_RANGES))
            print(f"  판별: {judge(counts, int(cam_cfg.get('min_pixels', 400)))} (min_pixels {cam_cfg.get('min_pixels', 400)})")
        if a.cmd == "roi" and a.save:
            cfg.setdefault("camera", {})["roi"] = a.box
            with open(a.config, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
            print(f"[저장] camera.roi = {a.box} → {a.config}")
    finally:
        cam.close()


if __name__ == "__main__":
    main()
