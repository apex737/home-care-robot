#!/usr/bin/env bash
# 시연용 한 번에 켜기 / 끄기.
#
#   scripts/demo.sh                    DB + 관제 화면 빌드 + 서버  (실제 터틀봇·실제 제어기는 각자 켬)
#   scripts/demo.sh --mock-robot       + Mock Robot 탭
#   scripts/demo.sh --controller       + 실제 약품 제어기 탭 (medication/controller/main.py)
#   scripts/demo.sh --controller-mock  + 장비 없는 약품 제어기 탭 (--adapter mock --no-home)
#   scripts/demo.sh --no-build         관제 화면 빌드 생략 (web 을 안 고쳤을 때 빠르게)
#   scripts/demo.sh --stream http://<IP>:8889   응급 영상 주소 (MediaMTX 가 도는 PC). 생략하면 이 PC 의 MediaMTX
#   scripts/demo.sh --no-mediamtx      이 PC 의 MediaMTX 를 켜지 않음 (영상 서버가 다른 PC 일 때)
#   MediaMTX 위치를 못 찾으면: MEDIAMTX_BIN=/경로/mediamtx scripts/demo.sh ...
#   scripts/demo.sh down               서버·Mock Robot·제어기 종료 + DB 정지
#
# 서버·로봇·제어기는 gnome-terminal 탭으로 따로 열린다(로그를 보고, 제어기에 r·s 를 입력할 수 있게).
# 관제 화면: http://localhost:8080  (다른 기기: http://<서버IP>:8080 — IP 는 이 스크립트가 출력)
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
JDK_DEFAULT="$HOME/.jdks/openjdk-21.0.2"

say() { printf '\033[1;34m[demo]\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m[demo]\033[0m %s\n' "$*" >&2; exit 1; }

# docker 가 sudo 없이 안 되면 sudo 로
if docker ps >/dev/null 2>&1; then DOCKER=(docker); else DOCKER=(sudo docker); fi

# 새 터미널 탭에서 명령 실행. 명령이 끝나도 탭은 남겨 로그를 볼 수 있게 한다.
tab() {
  local title=$1 cmd=$2
  if command -v gnome-terminal >/dev/null 2>&1; then
    gnome-terminal --tab --title="$title" -- bash -c "cd '$ROOT'; $cmd; echo; echo '[$title] 종료됨 — Enter 로 탭 닫기'; read"
  else
    mkdir -p "$ROOT/.demo-logs"
    say "gnome-terminal 이 없어 백그라운드로 실행: $title → .demo-logs/$title.log"
    (cd "$ROOT" && nohup bash -c "$cmd" >"$ROOT/.demo-logs/$title.log" 2>&1 </dev/null &)
  fi
}

down() {
  say "Mock Robot · 약품 제어기 · 서버 · MediaMTX 종료 (Ctrl+C 와 같은 SIGINT)"
  pkill -INT -x mediamtx || true
  "${DOCKER[@]}" stop homecare-mediamtx >/dev/null 2>&1 || true
  pkill -INT -f "mock-robot/mock_robot.py" || true
  pkill -INT -f "medication/controller/main.py" || true
  pkill -INT -f "com.homecare.homecare.HomecareApplication" || true
  sleep 2
  say "DB 정지 (데이터는 남음)"
  (cd "$ROOT" && "${DOCKER[@]}" compose stop)
  say "끝"
}

[[ "${1:-}" == "down" ]] && { down; exit 0; }

MOCK_ROBOT=0; CONTROLLER=""; BUILD=1; STREAM=${STREAM_BASE_URL:-}; MEDIAMTX=1
args=("$@")
for ((i = 0; i < ${#args[@]}; i++)); do
  a=${args[$i]}
  case $a in
    --stream) i=$((i + 1)); STREAM=${args[$i]:-}; [[ -n "$STREAM" ]] || die "--stream 다음에 주소 (예: http://192.168.0.20:8889)" ;;
    --mock-robot) MOCK_ROBOT=1 ;;
    --controller) CONTROLLER=real ;;
    --controller-mock) CONTROLLER=mock ;;
    --no-build) BUILD=0 ;;
    --no-mediamtx) MEDIAMTX=0 ;;
    -h|--help) sed -n 2,16p "$0"; exit 0 ;;
    *) die "모르는 옵션: $a (--help)" ;;
  esac
done

cd "$ROOT"
[[ -f .env ]] || die ".env 가 없습니다 (DB 비밀번호)."
IP=$(hostname -I 2>/dev/null | awk '{print $1}')

# ---------------------------------------------------------------- 0. 영상 서버 (MediaMTX)
# 로봇 노트북이 이 PC 의 MediaMTX 로 영상을 보내고(rtsp 8554), 관제 화면은 8889 에서 본다.
start_mediamtx() {
  if curl -s -o /dev/null --max-time 2 http://localhost:8889/; then
    say "MediaMTX 이미 실행 중 (8889)"; return 0
  fi
  local bin="" c
  for c in "${MEDIAMTX_BIN:-}" "$(command -v mediamtx 2>/dev/null || true)" \
           "$HOME/mediamtx/mediamtx" "$HOME/Downloads/mediamtx/mediamtx" "$HOME/tools/mediamtx/mediamtx" \
           "$ROOT/tools/mediamtx/mediamtx" /usr/local/bin/mediamtx /opt/mediamtx/mediamtx; do
    [[ -n "$c" && -x "$c" ]] && { bin=$c; break; }
  done
  if [[ -n "$bin" ]]; then
    say "MediaMTX 켜기: $bin (새 탭)"
    tab mediamtx "cd '$(dirname "$bin")' && '$bin'"     # 같은 폴더의 mediamtx.yml 을 읽는다
  elif "${DOCKER[@]}" image inspect bluenviron/mediamtx >/dev/null 2>&1; then
    say "MediaMTX 켜기: docker bluenviron/mediamtx"
    "${DOCKER[@]}" run -d --rm --name homecare-mediamtx --network host bluenviron/mediamtx >/dev/null
  else
    printf '\033[1;33m[demo]\033[0m MediaMTX 를 찾지 못했습니다 — 영상 없이 계속합니다.\n'
    echo "       MEDIAMTX_BIN=/경로/mediamtx scripts/demo.sh ... 로 위치를 알려 주세요"
    return 1
  fi
  for i in $(seq 1 10); do
    curl -s -o /dev/null --max-time 1 http://localhost:8889/ && return 0
    sleep 1
  done
  printf '\033[1;33m[demo]\033[0m MediaMTX 가 8889 에서 응답하지 않습니다 — mediamtx 탭을 확인하세요.\n'
}
if [[ $MEDIAMTX == 1 ]]; then
  if start_mediamtx && [[ -z "$STREAM" ]]; then STREAM="http://${IP:-localhost}:8889"; fi
fi

# ---------------------------------------------------------------- 1. DB
say "1/3 DB 컨테이너 켜기"
"${DOCKER[@]}" compose up -d
for i in $(seq 1 30); do
  status=$("${DOCKER[@]}" inspect -f '{{.State.Health.Status}}' homecare-mysql 2>/dev/null || echo none)
  [[ "$status" == "healthy" ]] && break
  sleep 2
done
[[ "$status" == "healthy" ]] || die "DB 가 60초 안에 준비되지 않았습니다: ${DOCKER[*]} compose logs mysql"

# ---------------------------------------------------------------- 2. 관제 화면 빌드
if [[ $BUILD == 1 ]]; then
  say "2/3 관제 화면 빌드 (web → server/src/main/resources/static)"
  if [[ -s "$HOME/.nvm/nvm.sh" ]]; then
    set +u; source "$HOME/.nvm/nvm.sh"; nvm use 22 >/dev/null || true; set -u
  fi
  node -v | grep -q '^v\(1[89]\|2[0-9]\)' || die "Node 18 이상이 필요합니다 (nvm use 22)."
  (cd web && { [[ -d node_modules ]] || npm install; } && npm run build >/dev/null)
else
  say "2/3 관제 화면 빌드 생략 (--no-build)"
fi

# ---------------------------------------------------------------- 3. 서버
say "3/3 서버 켜기 (새 탭)"
if pgrep -f "com.homecare.homecare.HomecareApplication" >/dev/null; then
  say "서버가 이미 실행 중 — 새로 켜지 않음 (관제 화면을 다시 빌드했으면 서버를 재시작해야 반영: scripts/demo.sh down)"
else
  JH=${JAVA_HOME:-}
  if [[ -z "$JH" ]] || ! "$JH/bin/java" -version 2>&1 | grep -q '"21'; then JH=$JDK_DEFAULT; fi
  [[ -x "$JH/bin/java" ]] || die "Java 21 이 없습니다: $JH"
  # 새 탭은 이 셸의 환경변수를 물려받지 않으므로 STREAM_BASE_URL 을 명령 안에서 넘긴다
  tab server "export JAVA_HOME='$JH' PATH='$JH/bin':\$PATH STREAM_BASE_URL='${STREAM%/}'; cd server && ./gradlew bootRun"
fi

say "서버 응답 기다리는 중 (처음 빌드면 1~2분)"
for i in $(seq 1 90); do
  curl -sf -o /dev/null http://localhost:8080/api/web/robots && break
  sleep 2
done
curl -sf -o /dev/null http://localhost:8080/api/web/robots || die "서버가 3분 안에 뜨지 않았습니다 — server 탭의 오류를 확인하세요."

# ---------------------------------------------------------------- 4. 선택: 로봇·제어기
if [[ $MOCK_ROBOT == 1 ]]; then
  say "주의: Mock Robot 은 실제 터틀봇과 같은 tb3-01 — 실제 터틀봇과 동시에 켜지 마세요"
  tab mock-robot "python3 '$ROOT/mock-robot/mock_robot.py'"
fi
if [[ -n "$CONTROLLER" ]]; then
  PY=python3
  [[ -x medication/.venv/bin/python ]] && PY="$ROOT/medication/.venv/bin/python"
  if [[ $CONTROLLER == real ]]; then
    tab controller "$PY '$ROOT/medication/controller/main.py'"
  else
    tab controller "$PY '$ROOT/medication/controller/main.py' --adapter mock --no-home"
  fi
fi

say "준비 완료"
echo "    관제 화면:   http://localhost:8080   (다른 기기: http://${IP:-<서버IP>}:8080)"
echo "    터틀봇 설정: server_url=http://${IP:-<서버IP>}:8080  토큰 dev-tb3-01-token"
echo "    응급 영상:   ${STREAM:-설정 안 됨 (--stream http://<로봇노트북IP>:8889)}"
echo "    끄기:        scripts/demo.sh down"
