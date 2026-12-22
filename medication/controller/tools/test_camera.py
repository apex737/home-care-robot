"""D435i 끝단 확인 도구 (화면 필요).

    python tools/test_camera.py

화면 조작:
    마우스 드래그       ROI(판정 영역) 다시 그리기
    마우스 클릭         그 점 주변 5x5의 HSV·깊이 출력 (색 범위 맞추기)
    b                  빈 벨트 깊이 기준 찍기 (끝단을 비운 상태에서!) → 저장
    s                  ROI·기준 저장 (config/camera_calib.yaml, config/belt_ref.npy)
    c                  check_end() 실행해서 결과 출력
    q                  종료
화면: 초록 = ROI, 빨강 = 물체로 본 픽셀, 위쪽 글자 = 실시간 판정
"""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import load_config, path, save_yaml   # noqa: E402
from vision.d435i_hsv import D435iVision           # noqa: E402

BELT_REF = "config/belt_ref.npy"


def main():
    cfg = load_config()
    ccfg = cfg.get("camera", {})
    cam = D435iVision(ccfg)
    r = cam.connect()
    print(r)
    if not r.ok:
        return
    drag = {"start": None, "now": None}
    win = "D435i end check"
    cv2.namedWindow(win)

    def on_mouse(ev, x, y, flags, _):
        if ev == cv2.EVENT_LBUTTONDOWN:
            drag["start"], drag["now"] = (x, y), (x, y)
        elif ev == cv2.EVENT_MOUSEMOVE and drag["start"]:
            drag["now"] = (x, y)
        elif ev == cv2.EVENT_LBUTTONUP and drag["start"]:
            (x1, y1), (x2, y2) = drag["start"], (x, y)
            drag["start"] = None
            if abs(x2 - x1) < 6 and abs(y2 - y1) < 6:
                bgr, dm = cam.last
                p = cv2.cvtColor(bgr[max(0, y - 2):y + 3, max(0, x - 2):x + 3], cv2.COLOR_BGR2HSV).reshape(-1, 3)
                d = dm[max(0, y - 2):y + 3, max(0, x - 2):x + 3]
                print(f"({x},{y}) HSV 중앙값={np.median(p, axis=0).astype(int).tolist()} "
                      f"min={p.min(0).tolist()} max={p.max(0).tolist()}  깊이={np.median(d[d > 0]) if (d > 0).any() else 0:.3f}m")
            else:
                cam.an.roi = [min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)]
                cam.an.belt_ref = None
                print("ROI =", cam.an.roi, "— 빈 벨트 기준을 다시 찍으세요 (b)")

    cv2.setMouseCallback(win, on_mouse)
    print("\n키는 터미널이 아니라 '카메라 창'을 한 번 클릭한 뒤 누르세요: b=빈 벨트 기준, s=저장, c=판정, q=종료\n")
    try:
        while True:
            res = cam.analyze_frame()
            bgr, dm = cam.last
            view = bgr.copy()
            x1, y1, x2, y2 = cam.an.roi
            c = cam.an.crop(bgr)
            obj, _ = cam.an.object_mask(cam.an.crop(dm), cam.an.color_masks(c))
            roi_view = view[y1:y2, x1:x2]
            roi_view[obj] = (0.5 * roi_view[obj] + np.array([0, 0, 127])).astype(np.uint8)
            cv2.rectangle(view, (x1, y1), (x2, y2), (0, 255, 0), 2)
            if drag["start"]:
                cv2.rectangle(view, drag["start"], drag["now"], (255, 255, 0), 1)
            ref = "있음" if cam.an.belt_ref is not None else "없음"
            txt = f"present={res['present']} med={res['medication_id']} conf={res['confidence']} px={res['object_px']} by={res['by']}"
            cv2.putText(view, txt, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)
            cv2.putText(view, f"belt ref: {'yes' if ref == '있음' else 'no (press b)'}", (8, 46),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)
            cv2.putText(view, "keys in THIS window: b=empty-belt ref  s=save  c=check  q=quit", (8, view.shape[0] - 12),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2)
            cv2.imshow(win, view)
            k = cv2.waitKey(30) & 0xFF
            if k == ord("q"):
                break
            if k == ord("b"):
                ref = cam.capture_belt_reference()
                print(f"빈 벨트 기준: ROI 깊이 중앙값 {np.median(ref[ref > 0]):.3f}m, 측정 안 된 픽셀 {(ref == 0).mean() * 100:.1f}%")
            if k == ord("s"):
                data = {"roi": cam.an.roi}
                if cam.an.belt_ref is not None:
                    np.save(path(BELT_REF), cam.an.belt_ref)
                    data["belt_ref_file"] = BELT_REF
                save_yaml(ccfg.get("calib_file", "config/camera_calib.yaml"), data)
                print("저장:", data)
            if k == ord("c"):
                print("check_end:", cam.check_end())
    finally:
        cam.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
