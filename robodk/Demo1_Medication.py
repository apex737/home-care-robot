# RoboDK 스테이션 트리에서 더블클릭: 시연 1 약을 침대의 어르신께
import os, sys
for d in (os.path.dirname(os.path.abspath(__file__)), r"C:\work\SSAFY_FINAL\robodk",
          os.path.expanduser("~/work/home-care-robot/robodk")):
    if os.path.exists(os.path.join(d, "homecare_sim.py")):
        sys.path.insert(0, d)
        break
import homecare_sim
homecare_sim.run("med")
