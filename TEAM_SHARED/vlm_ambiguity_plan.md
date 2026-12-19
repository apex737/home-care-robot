# 애매한 경우에만 VLM 보조 판단 — 구현 계획 (네이티브 Ubuntu)

작성 12/19 · 담당: 터틀봇 담당 · 상태: **구현·Ubuntu 실측 완료 (12/19)**, 기본값 `vlm_enabled: false` · 결과는 9절

## 0. 결론: 이 작업은 네이티브 Ubuntu에서 한다

시연 노트북은 지금 WSL을 쓰는 노트북과 **같은 기기의 듀얼부팅 Ubuntu 22.04**다. VLM 작업은 Ubuntu로 넘어가서 하는 게 맞다.

| 이유 | 설명 |
|---|---|
| VRAM을 실제 조건으로 재야 함 | 6GB에 YOLO26m-pose + VLM을 같이 올리는 게 이 작업의 가장 큰 위험. WSL은 Windows 화면·드라이버가 VRAM을 같이 쓰고 CUDA를 한 겹 거쳐서, 측정값이 시연 때와 다르다 |
| llama.cpp CUDA 빌드 | 네이티브에서 빌드한 바이너리를 시연 때 그대로 쓴다. WSL에서 만든 건 옮겨 쓸 수 없음 |
| 지연 시간 | "3초 안에 답" 기준을 시연 환경에서 재야 의미가 있다 |
| 일정 | 12/21부터 HW 시간엔 코드 작성 금지. 12/20까지 Ubuntu에서 끝나 있어야 함 |

WSL은 Gazebo 장면 시험용으로 계속 써도 되지만, **VLM 지연·VRAM 숫자는 Ubuntu에서 잰 것만** 문서와 발표에 쓴다.

## 1. 목표와 범위

**목표**: 평소에는 YOLO Pose + 규칙 정책(`tb3_core/policy.py`)으로 돌고, 규칙이 "애매함"으로 분류한 순간에만 VLM에 사진 한 장을 물어 **다음 행동 선택을 돕는다**. VLM은 관제사에게 보여 줄 문장을 만드는 용도가 아니다.

**하는 것**
- 정책이 이미 애매하다고 보는 4곳에서만 호출 (2절)
- 답은 열거값 JSON만 받음. 형식이 틀리거나 3초를 넘기면 버리고 규칙 결과를 씀
- 설정 `vlm_enabled` (기본 `false`). 실물에서 문제가 생기면 끄기만 하면 됨

**하지 않는 것**
- `emergency_started`를 VLM 답을 기다려서 보내기 (CLAUDE.md 원칙)
- 규칙이 이미 내린 신고를 VLM이 취소하기
- 순찰 중 매 프레임 호출, 이동·주행 명령을 VLM이 직접 만들기
- 복약 트레이 확인, 장애물 종류 인식 (이번 범위 밖)

## 2. 호출 지점 (`policy.py`의 기존 reason 기준)

| 정책 reason | 지금 동작 | VLM 답을 쓰는 방법 |
|---|---|---|
| `unclear_posture_on_floor` (순찰 중) | 멈춰서 관찰 | `person=yes`이고 `posture=lying`이면 관찰 시작 시점부터 후보로 봄 (관찰은 그대로 함) |
| `posture_unclear_change_viewpoint` | 정해진 각도 목록 순서대로 다시 보기 | `look_from`으로 후보 순서만 바꿈. 실제 접근점과 안전 확인은 지금처럼 costmap과 `geometry.py` |
| `lost_change_viewpoint` | 다시 보기 | `occluded_by != none`이면 "사라짐"이 아니라 "가려짐"으로 기록하고 다시 보기 계속 |
| `final_call` (다시 보기 다 씀) | 누운 시간이 쌓였으면 suspected, 아니면 dismiss | dismiss로 끝나려던 경우에 `person=yes`이고 `surface=floor`이면 **suspected로 올림** |

### 비대칭 원칙 (질문 방어 핵심)
VLM은 결론을 **위험 쪽(신고·더 보기)으로만** 바꿀 수 있다. 규칙이 신고로 정한 것을 내리지 못한다. 사람을 놓치는 비용(방치)이 헛신고 비용보다 훨씬 크기 때문이다. VLM이 틀려도 최악은 "suspected 헛신고 1건"이다.

## 3. 입출력

**입력**: 지금 카메라 프레임 640×480 JPEG + `person_observation`의 `box` 주변을 넉넉히 자른 영상 (박스가 없으면 전체 프레임) + 짧은 질문.

**프롬프트 요지** (영어로 쓰는 게 작은 모델에 유리)
> 이 사진에 사람 또는 **사람 모형(마네킹)**이 있는가? 있다면 자세, 놓인 면, 무엇에 가려졌는지, 더 잘 보려면 로봇이 어느 쪽으로 가야 하는지 아래 JSON으로만 답하라.

마네킹을 명시하지 않으면 VLM이 3D 프린트 마네킹을 "인형"으로 보고 `person=no`라고 답할 수 있다.

**출력 스키마** (llama-server의 JSON 스키마 제약으로 강제)
```json
{
  "person":      "yes | no | unclear",
  "posture":     "lying | sitting | standing | unclear",
  "surface":     "floor | bed | sofa | unclear",
  "occluded_by": "blanket | furniture | frame_edge | none",
  "look_from":   "left | right | closer | none"
}
```

## 4. 환경 준비 (Ubuntu, 12/19~20)

1. **llama.cpp CUDA 빌드**
   ```bash
   sudo apt install -y build-essential cmake libcurl4-openssl-dev
   git clone https://github.com/ggml-org/llama.cpp ~/tb3_tools/llama.cpp
   cd ~/tb3_tools/llama.cpp && cmake -B build -DGGML_CUDA=ON && cmake --build build -j --config Release
   ```
2. **모델**: 1순위 `Qwen/Qwen3-VL-4B-Instruct-GGUF`의 Q4_K_M + mmproj. 파일 이름은 받기 전에 모델 페이지에서 확인한다.
   ```bash
   ~/tb3_tools/llama.cpp/build/bin/llama-server -hf Qwen/Qwen3-VL-4B-Instruct-GGUF:Q4_K_M \
       -ngl 99 -c 4096 --host 127.0.0.1 --port 8090
   ```
   VRAM이 모자라면 순서대로: ① `-c 2048` ② mmproj를 CPU로 (`--no-mmproj-offload`) ③ 2B 모델로 내림 ④ VLM만 관제 서버 노트북에서 실행 (로봇은 멈춰 있을 때만 부르므로 네트워크 지연은 문제 없음)
3. **VRAM 확인**: Gazebo 없이 `vision_node`(YOLO26m-pose)를 띄운 상태에서 llama-server를 올리고 `nvidia-smi`로 합계를 적는다. 기준: **합계 5.5GB 이하**
4. **스모크 시험**: `figure_3d/`의 마네킹 웹캠 사진(서 있음·누움 각 2장 이상)과 Gazebo 캡처를 넣어 JSON 형식이 지켜지는지, 마네킹을 `person=yes`로 보는지, 응답 시간이 얼마인지 확인

## 5. 구현 할 일 (파일별)

- [x] `tb3_core/vlm_client.py` (ROS 무관): llama-server `/v1/chat/completions`에 이미지(base64)와 스키마를 보내고, 타임아웃·HTTP 오류·스키마 위반이면 `None`. 응답을 dataclass로 반환
- [x] `tb3_core/policy.py`: `decide()`가 관찰 요약의 `vlm` 필드(없으면 `None`)를 읽어 2절의 4곳에만 반영. `vlm=None`이면 지금과 결과가 완전히 같아야 함
- [x] `tb3_core/robot_node.py`
  - 카메라 최신 프레임 1장을 보관 (지금 `stream_topic`은 응급 중에만 구독하므로 별도로)
  - 2절 reason이 처음 나온 순간 **별도 스레드**에서 VLM 호출 (정책 tick 0.2초를 막지 않음). 같은 관찰에서 중복 호출 금지, 자리당 최대 2회
  - 답이 오면 `Finding`에 저장해 다음 `summary()`부터 `vlm`으로 들어가게 함
  - `[VLM] 질문 이유 → 답 (지연 1.8s)` 형식으로 로그 → 발표 자료에 쓸 근거
- [x] `config/robot.yaml`: `vlm_enabled: false`, `vlm_url: http://127.0.0.1:8090`, `vlm_timeout_sec: 3.0`, `vlm_max_calls_per_spot: 2`
- [x] `test/test_vlm_policy.py`: 가짜 VLM 답으로 ① `vlm=None`이면 결과가 기존과 같음 ② VLM이 신고를 취소하지 못함 ③ `final_call`이 suspected로 올라감 ④ `look_from`으로 다시 보기 순서가 바뀜
- [x] `step/step5.md` 진행 기록 한 줄, `step/design_decisions.md`에 비대칭 원칙 기록

## 6. 검증 기준

| 항목 | 기준 |
|---|---|
| VRAM (YOLO + VLM) | 5.5GB 이하 |
| VLM 응답 시간 (640×480 한 장) | 중앙값 3초 이하 |
| JSON 형식 위반 | 20회 중 0회 |
| 마네킹 인식 (`person=yes`) | 웹캠·Gazebo 사진 10장 중 8장 이상 |
| 단위 시험 | 기존 `test_step5.py` 포함 전부 통과 |
| 시뮬 장면 | 책장 가림 장면(`tools/sim/occlusion`)에서 "규칙만" vs "규칙+VLM"의 다시 보기 횟수·확정까지 시간 비교 |

## 7. 중단 기준

**12/20 저녁까지** VRAM 기준이나 응답 시간 기준을 못 맞추면 `vlm_enabled: false`로 두고, 발표에서는 "확장 설계 + Ubuntu 실측값"으로만 설명한다. 12/21~23 HW 시간에는 VLM을 켜지 않는다(측정만 가능하면 백업 영상 녹화 뒤에).

## 8. 질문 방어용 요점

- **왜 VLM을 항상 안 쓰나**: 6GB에서 매 프레임은 불가능하고, 대부분의 장면은 YOLO+규칙으로 충분하다. 확신이 부족할 때만 더 비싼 판단을 부르는 것 자체가 능동 인지다.
- **VLM이 틀리면**: 비대칭 원칙. 신고를 막지 못하고, 최악은 suspected 헛신고. 타임아웃이면 규칙 결과.
- **한계**: 처음부터 이불을 완전히 덮은 사람은 YOLO 후보가 안 생겨 VLM이 불리지 않는다. "가려져 애매한 사람 확인"까지만 주장한다.

## 참고
- [Qwen/Qwen3-VL-4B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF)
- [bartowski/Qwen_Qwen3-VL-4B-Instruct-GGUF (양자화 종류)](https://huggingface.co/bartowski/Qwen_Qwen3-VL-4B-Instruct-GGUF)
- [llama.cpp 멀티모달 문서 (`-hf`, `--mmproj`)](https://github.com/ggml-org/llama.cpp/blob/master/docs/multimodal.md)
- [llama.cpp 이슈: 서버 요청에 `json_schema` 사용 예](https://github.com/ggml-org/llama.cpp/issues/17071)

## 9. 구현·실측 결과 (12/19, 시연 노트북 Ubuntu 22.04, RTX 4050 Laptop 6GB)

### 환경 (계획서 4절과 다른 점)
- **llama.cpp 공식 미리 빌드 파일은 못 씀**: glibc 2.38(Ubuntu 24.04)이 필요하다. 22.04는 2.35라 소스에서 빌드했다.
- **CUDA 툴킷은 sudo 없이 설치**: NVIDIA 공식 pip 패키지(CUDA 13.0의 nvcc·런타임·cuBLAS·CCCL·NVML 헤더)를 `~/tb3_tools/cuda13`에 모았다. CUDA 12 pip 패키지에는 nvcc 본체가 없다. 드라이버 580이 CUDA 13.0을 지원한다.
- llama.cpp `b13494`, `-DCMAKE_CUDA_ARCHITECTURES=89`. 설치 전체: `bash tools/vlm/install.sh`, 서버: `bash tools/vlm/serve.sh start`
- 모델: `Qwen3VL-4B-Instruct-Q4_K_M.gguf`(2.5GB) + `mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf`(0.45GB), `-ngl 99 -c 4096`

### 6절 기준 대비

| 항목 | 기준 | 결과 | |
|---|---|---|---|
| VRAM (YOLO26m-pose + VLM) | 5.5GB 이하 | **4549 MiB** (VLM 3990 + 비전 노드 532) | 통과 |
| 응답 시간 (640×480 한 장) | 중앙값 3초 이하 | **1.21초** (최대 1.45초, YOLO 동시 실행 중 1.23초) | 통과 |
| JSON 형식 위반 | 20회 중 0회 | **0/20** (Gazebo) + 0/9 (웹캠) | 통과 |
| 마네킹 인식 `person=yes` | 10장 중 8장 이상 | **Gazebo 18/18, 웹캠 8/8** (빈 장면 `no` 3/3) | 통과 |
| 자세 | (참고) | Gazebo 18/18, 웹캠 8/8 | |
| 단위 시험 | 전부 통과 | **166개 통과** (기존 151 + VLM 15) | 통과 |
| 시뮬 장면 | 책장 가림 규칙만 vs 규칙+VLM | **아직 안 함** (아래 headon 통합 확인만) | 남음 |

- Gazebo 사진: `tools/vlm/capture_sim.py`로 로봇 카메라 원본을 찍었다(누움 7자세·서 있음 2·빈 장면 1). 웹캠 사진은 판정 화면 캡처라 위쪽 글자 띠를 자르고 썼지만 **골격 선·박스가 남아 있어 VLM에 유리한 조건**이다. 실물 카메라 원본으로 다시 재야 한다.
- 데이터: `step/data/vlm/` (사진, `smoke_*.csv`, `headon_robot_log.txt`)
- **VLM이 돌 때 YOLO 추론이 느려진다**: 48ms → 154ms. VLM은 로봇이 멈춰 있을 때만 부르므로 순찰에는 영향이 없다.

### 구현하며 정한 것
- **사진은 전체 한 장 (`vlm_images: full`)**: 계획서 3절의 '전체 + 사람 주변 자른 사진'으로 보냈더니, 잘린 가장자리를 보고 매번 `occluded_by=frame_edge`(가려짐)로 답했다. 그러면 정책이 가려짐으로 알고 다시 보기를 1번 더 한다. 두 장 모드는 설정으로만 남겼다.
- **다시 보기·마지막 판단 직전에는 답을 기다린다 (최대 timeout + 1초)**: `look_from`(후보 순서)과 '가려짐' 판단은 다시 보기 지점을 고르기 전에 있어야 쓸모가 있다. 그래서 `reposition`(VLM_REASONS)과 마지막 판단의 `dismiss` 직전에만 이 자리에 머물며 답을 기다린다. **`report_emergency`는 절대 기다리지 않는다.** 순찰 중 `unclear_posture_on_floor`로 멈출 때는 기다리지 않고 관찰하는 동안 답을 받는다.
- **답은 찍은 시점에만 쓴다**: `look_from`·가려짐·'이 시점의 누움 후보'는 그 사진을 찍은 시점(`repositions` 번호)의 증거로만 쓴다. '바닥에 사람을 본 적 있음'(`vlm_floor_person`)은 자리를 옮겨도 유지한다.
- 가려짐(`occluded_by != none`)이면 `occluded_change_viewpoint`로 다시 보기를 **1번 더** 허용한다. 다 쓰면 `person_occluded`로 마지막 판단을 한다.
- 마지막 판단에서 올릴 때의 reason은 `vlm_person_on_floor(<why>)`, severity는 `suspected`다. 누워도 되는 구역이나 가구 위면 올리지 않는다.

### 시뮬 통합 확인 (headon: 거실, 머리가 로봇 쪽)
`step/data/vlm/headon_robot_log.txt`. 정면에서 자세 미확정 → `reposition` 직전 VLM 대기 → 답(지연 1.9초) → 옆으로 이동해 누움 확정 → 10초 정지 → `report_emergency(lying_on_floor_still)`. 신고는 규칙이 냈고 VLM을 기다리지 않았다.
- 이때 VLM은 머리가 카메라 쪽인 누움을 **`standing`으로 잘못 봤다**. Gazebo 원본 사진(`sim_lying_head_end_60cm`)에서는 맞혔으므로, 더 멀리 단축되어 보인 장면에서 틀린 것이다. 비대칭 원칙 덕분에 결과는 나빠지지 않았다(`person=yes`, `surface=floor`로 기록 → 마지막 판단이 dismiss였다면 suspected로 올라갔을 것).

### 남은 일
- 6절 시뮬 비교: 책장 가림 장면(`tools/sim/occlusion`)에서 '규칙만' vs '규칙+VLM'의 다시 보기 횟수와 확정까지 걸린 시간
- 실물 카메라 원본으로 인식률 재측정 (12/21 이후, 백업 영상 녹화 뒤)
