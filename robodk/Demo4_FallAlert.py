# RoboDK 스테이션 트리에서 더블클릭: 시연 4 낙상 감지와 신고
import os, sys
for d in (os.path.dirname(os.path.abspath(__file__)), r"C:\work\SSAFY_FINAL\robodk",
          os.path.expanduser("~/work/home-care-robot/robodk")):
    if os.path.exists(os.path.join(d, "homecare_sim.py")):
        sys.path.insert(0, d)
        break
import homecare_sim
homecare_sim.run("fall")
