# 홈케어 로봇 통합 관제 시스템

> `qkswj1248/homecare-robot-system` 의 `main`(a69acdd)을 기록째 합친 폴더다. 로봇 코드는 이 저장소의 `ros2_ws/`, 로봇 노트북에서 이 서버를 켜는 방법은 [`tools/server`](../tools/server/README.md).

| 폴더 | 내용 | 담당 |
|---|---|---|
| `server/` | Spring Boot 서버 (로봇 3개·약품 2개 API, 명령, SSE, 스케줄러) | 서버·약품 |
| `web/` | Vue 관제 화면 | 서버·약품 |
| `infra/db/init/` | MySQL 스키마·개발용 시드(장비 토큰) | 서버·약품 |
| `mock-robot/` | 터틀봇 대신 서버와 통신하는 가짜 로봇 | 서버·약품 |
| `medication/controller/` | 약품 작업 제어기 (Dobot·컨베이어·D435i·SO-ARM, 장비별 mock/real) | 서버·약품 |
| `medication/conveyor-rp5/` | RP5 에서 도는 컨베이어 TCP 서버 | 서버·약품 |

## 실행 (서버 PC)

```bash
docker compose up -d                       # MySQL (처음이면 스키마·시드 자동 적용)
cd server && ./gradlew bootRun             # 또는 IntelliJ 에서 HomecareApplication
cd web && npm install && npm run dev       # 개발 중: http://localhost:5173
```

## 같은 LAN 에서 다른 기기 접속 (데모 구성)

데모는 같은 공유기(LAN) 안에서 한다. 로봇·약품 제어기·관제 노트북은 **서버 PC 의 8080** 으로만 접속한다.
DB(3306)는 서버 PC 안에서만 열려 있다.

1. **서버 PC IP 확인·고정**: `hostname -I` (공유기에서 고정 IP 로 잡아 두기)
2. **방화벽**(켜져 있을 때): `sudo ufw allow 8080/tcp` (개발 중 Vite 도 쓰면 `sudo ufw allow 5173/tcp`)
3. **관제 화면을 서버에 포함**(데모 권장 — Node 가 없는 PC·태블릿에서도 `http://<서버IP>:8080`):
   ```bash
   cd web && npm run build                 # → server/src/main/resources/static/
   # 서버 재시작 후 http://<서버IP>:8080
   ```
4. **각 기기 설정**
   - 터틀봇: `SERVER_URL=http://<서버IP>:8080`, 토큰 `dev-tb3-01-token`
   - Mock Robot: `python3 mock_robot.py --server http://<서버IP>:8080`
   - 약품 제어기: `medication/controller/config.json` 의 `server`
5. **접속 확인**(다른 기기에서): `curl http://<서버IP>:8080/api/web/robots` → `[]` 또는 JSON 이면 성공
   - 안 되면: 같은 와이파이인지, 와이파이가 기기 간 통신을 막는지(AP 격리), 방화벽 순서로 확인

> 인증: 장비 API(`/api/robot/*`, `/api/medication/*`)는 고정 토큰. 관제 API(`/api/web/*`)는 같은 LAN 전제로 인증 없음.
> 실제 배포라면 HTTPS 와 관제 로그인이 필요하다(이번 범위 밖).
