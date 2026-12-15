# 관제 화면 (Vue 3 + Vite)

```bash
cd web
npm install        # 처음 한 번
npm run dev        # http://localhost:5173
```

- `/api` 요청은 Vite 가 Spring 서버(기본 http://localhost:8080)로 넘긴다. 서버가 다른 PC 면 `API_TARGET=http://<IP>:8080 npm run dev`
- 실시간 갱신은 SSE(`/api/web/stream`). 연결이 끊기면 브라우저가 자동 재연결하고, 다시 연결되면 전체 상태를 다시 읽는다.
- 소리 알림은 브라우저 정책상 화면을 한 번 클릭한 뒤부터 난다.
- Mock Robot 과 함께 확인: `cd ../mock-robot && python3 mock_robot.py` → `b`(경로 B) 또는 화면의 mmWave 버튼(경로 A)
