# Step 2. NAV2 방 이름 좌표 이동 go_to

## 목표
방 이름(living / bedroom / kitchen / bathroom) 또는 좌표 (x, y)를 주면 NAV2로 그 위치까지 가는 `go_to` 기능을 만든다. 이후 순찰(Step 3)과 응급 접근(Step 5·6)이 모두 이걸 쓴다.

## 완료 기준
- [ ] 방 이름 4개 각각에 대해 `go_to` 성공 (10회 중 9회 이상)
- [ ] 좌표 (x, y) 직접 지정 이동도 동작
- [ ] 결과가 `nav_state` 값(idle / moving / arrived / failed)으로 나옴
- [ ] 현재 위치로 `room` 판정 함수 동작 (방 다각형 안/밖)

## 환경
- Step 1의 `home-01` 맵, Gazebo, NAV2

## 할 일
- [ ] NAV2 bringup을 `home-01` 맵으로 실행, RViz2 2D Goal로 이동 확인
- [ ] 설정 파일(yaml)에 방 이름 → 대표 좌표(x, y, yaw) 정의
- [ ] 설정 파일에 방 이름 → 경계 다각형 정의 (pose → room 판정용)
- [ ] `go_to` 구현: ROS 2 action(NavigateToPose) 클라이언트 감싸기, 방 이름·좌표 둘 다 받기
- [ ] 이동 중 취소(cancel) 동작 확인 (응급 전환 때 순찰 중단에 필요)
- [ ] 실패 처리: 경로 없음, 타임아웃 → `failed`
- [ ] 방 4개 반복 이동 테스트 후 성공률 기록

## 참고
- heartbeat 필드: `pose {x, y, yaw}`, `room`, `nav_state` (위치 추정 불가 시 pose·room = null)

## 진행 기록

| 날짜 | 한 일 | 막힌 점 / 메모 |
|---|---|---|
|  |  |  |

## 결과 보고

- 완료일:
- 완료 기준 충족 여부:
- 결과물 (코드 경로, 영상·스크린샷, 로그):
- 측정값:
- 남은 문제 / 다음 스텝에 넘길 것:

