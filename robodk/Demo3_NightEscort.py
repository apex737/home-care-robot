# RoboDK 스테이션 트리에서 더블클릭: 시연 3 야간 화장실 동행
import os, sys
for d in (os.path.dirname(os.path.abspath(__file__)), r"C:\work\SSAFY_FINAL\robodk",
          os.path.expanduser("~/work/home-care-robot/robodk")):
    if os.path.exists(os.path.join(d, "homecare_sim.py")):
        sys.path.insert(0, d)
        break
import homecare_sim
homecare_sim.run("night")
