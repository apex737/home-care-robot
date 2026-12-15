# 컨베이어 서버 (라즈베리파이 5)

약품 제어기(노트북)가 TCP(기본 5050)로 `run / start / stop / status` 를 보내면 모터를 돌린다.

```bash
# RP5 에 복사 후 (노트북에서)
scp conveyor_server.py <user>@<RP5_IP>:~/
ssh <user>@<RP5_IP>
sudo apt install python3-gpiozero python3-lgpio   # 한 번만
python3 conveyor_server.py                         # GPIO 모터
python3 conveyor_server.py --backend fake          # 모터 없이 통신만 시험
```

**21일 전에 할 일: 모터 연결 맞추기.** 실습 때 SSH 로 컨베이어를 돌린 코드(핀 번호·드라이버 방식)에 맞춰
`conveyor_server.py` 위쪽 `MOTOR_*` 값과 `GpioMotor` 를 고친다. 지금 값은 일반 DC 모터 드라이버(L298N 등) 기준의 자리표시다.

안전: 연결이 끊기거나 오류가 나면 정지, `start` 뒤 20초 안에 `stop` 이 없으면 자동 정지, Ctrl+C 시 정지.
방화벽이 켜져 있으면 `sudo ufw allow 5050/tcp`.
