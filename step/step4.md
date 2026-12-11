# Step 4. YOLO Pose 낙상(누움) 필터 — 노트북 웹캠

## 목표
노트북 웹캠으로 yolo26n-pose를 돌려 사람의 자세(standing / sitting / lying / unknown)와 움직임을 판정하는 모듈을 만든다. 로봇과 독립된 모듈이라 Step 1~3과 병행한다.

## 완료 기준
- [ ] 웹캠 실시간 추론, 노트북 GPU에서 10fps 이상
- [ ] 서 있음 / 앉음 / 바닥 누움을 각각 10회 중 9회 이상 맞게 판정
- [ ] 잠깐 숙이기·넘어질 듯한 동작은 `lying` 으로 확정되지 않음 (시간 누적 필터)
- [ ] 출력이 heartbeat `person` 필드 형태로 나옴
- [ ] 마네킹(3D 프린팅) 사진에서도 사람으로 잡히는지 확인

## 환경
- 노트북 웹캠, GPU(VRAM 6GB), Ultralytics
- 실물 터틀봇은 Pi 카메라라 깊이(depth) 없음 → RGB 키포인트만으로 판정. Pi4는 압축 이미지 약 5fps 전송, 추론은 노트북

## 할 일
- [ ] Ultralytics 설치, yolo26n-pose 웹캠 실행 확인
- [ ] 설정 파라미터로 분리: 모델 경로, `imgsz`, conf 임계값, 프레임 창 크기, 비율 임계값
- [ ] 사람 conf 임계값 0.55~0.60 사이에서 조정
- [ ] 주 판정: 키포인트 수평 판정 (어깨·엉덩이 중심을 잇는 몸통 축 각도가 수평에 가까우면 누움)
- [ ] 보조 판정: bbox W/H > 1.25
- [ ] 시간 누적: 최근 10~15프레임 중 70% 이상 lying 이면 `posture=lying` 확정
- [ ] `activity` (moving / stationary): 키포인트 이동량으로 판정 (Step 5 경로 B의 10초 관찰에 사용)
- [ ] `observation_quality`: valid / occluded(키포인트 부족) / unavailable(카메라 없음)
- [ ] 얼굴 키포인트(코·눈·귀) 보임 여부 함수 (Step 6 유효 사진 판정에 사용)
- [ ] 입력을 웹캠 ↔ ROS 2 이미지 토픽(Gazebo 카메라, 실물 Pi 카메라)으로 바꿀 수 있게 구조화
- [ ] 판정 결과 녹화 영상 남기기 (발표 자료용)

## 참고: person 필드
`detected` (관찰 불가 null, 유효 관찰에서 미발견 false), `confidence`, `room`, `posture`, `activity`, `observation_quality`, `observed_at`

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

