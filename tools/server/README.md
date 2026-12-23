# 관제 서버 실행·시험 도구

`mock_server/` 를 없애고 실제 관제 서버([`homecare_system/`](../../homecare_system), Spring Boot + MySQL + Vue)로 바꿨다 (12/23).

| 파일 | 쓰임 |
|---|---|
| `server.sh` | 이 PC 에서 서버·DB 켜기/끄기. `up.sh`·`demo.sh`·`real_arena.sh`·시뮬 시험이 부른다. 이미 떠 있는 서버는 그대로 쓰고 끄지 않는다 |
| `client.py` | 관제 API 클라이언트. 명령줄로도 쓴다 (`status` `events` `watch` `med` `check` `mmwave X Y` `end`) |
| `fault_proxy.py` | 로봇과 서버 사이에서 끊김·503·ACK 유실을 흉내 (Step 7 시험) |
| `contract_test.py` | 로봇의 실제 전송 코드(`tb3_core`)를 진짜 서버에 붙여 보는 시험. ROS 불필요, 약 1분 |

## 처음 한 번

```bash
bash tools/server/server.sh install   # docker·Java 21 이 없는 PC 만. ~/tb3_tools 에 JDK 21·MySQL (sudo 불필요)
bash tools/server/server.sh start     # 첫 실행은 빌드까지 (Gradle·npm 이 인터넷에서 받음)
```

관제 화면은 <http://localhost:8080>, 다른 기기에서는 `http://<이 PC IP>:8080`. DB·사진·로그는 `~/.tb3/server` 에 쌓인다.

서버를 다른 PC 에서 돌리면 (서버 PC 는 `homecare_system/scripts/demo.sh`) 로봇 노트북의 `~/tb3_demo/robot_demo.yaml` 의 `server_url` 만 그 주소로 바꾼다. `up.sh` 는 그 서버를 쓰고 여기서는 켜지 않는다.

## 예전 Mock 서버에서 바뀐 것

| 예전 | 지금 |
|---|---|
| `GET /mock/status` | `client.py status` (`/api/web/robots`) |
| `GET /mock/events`, `/mock/captures` | `client.py events` (`/api/web/incidents/{id}`) |
| `POST /mock/command` | `client.py med·check·mmwave·end` (`/api/web/robots/tb3-01/commands`) |
| `deliver_medication` | `medication_reminder` (로봇은 두 이름을 같게 처리) |
| `POST /mock/fault` | `fault_proxy.py` 의 `POST /_fault` |
| `POST /mock/wake` | 계산은 `tools/sim/wake_replay.py`, 명령은 `check_resident` |
| 토큰 `dev-token` | `dev-tb3-01-token` |
| seq 누락·중복 재전송 횟수 집계 | 없음 (서버가 저장하지 않음) |

- 기록이 DB 에 남으므로 `~/.tb3/event_ids.json` 을 지우면 안 된다. 사고 번호가 겹쳐 서버가 409 로 거절한다.
- DB 를 새로 만들면 `command_id` 가 `cmd-001` 부터 다시 시작하므로 로봇도 다시 켠다.
- 로봇 단위 시험(`ros2_ws/src/tb3_core/test`)은 자바·DB 없이 돌도록 메모리 대역 `robot_api_stub.py` 를 쓴다. 실제 서버와 맞는지는 `contract_test.py` 가 본다.
