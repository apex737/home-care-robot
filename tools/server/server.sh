#!/bin/bash
# 관제 서버(homecare_system/server, Spring Boot + MySQL)를 이 PC 에서 켜고 끈다. 예전 mock_server 자리.
#   bash tools/server/server.sh start     # 켜기. 주소에 이미 서버가 떠 있으면 그대로 씀 (그 서버는 stop 으로 끄지 않음)
#   bash tools/server/server.sh stop      # 이 스크립트가 켠 서버·DB 만 끄기 (기록은 DB 에 남음)
#   bash tools/server/server.sh status | log
#   bash tools/server/server.sh build     # 서버·관제 화면 다시 빌드 (start 는 빌드 결과가 없거나 소스가 더 새로우면 알아서 함)
#   bash tools/server/server.sh install   # docker·Java 21 이 없는 PC: ~/tb3_tools 에 JDK 21 과 MySQL 을 받아 둠 (sudo 불필요)
#
# DB 고르는 순서: DB_HOST 환경변수(이미 있는 MySQL) → ~/tb3_tools/mysql → docker (homecare_system/docker-compose.yml, .env 필요)
# 환경변수: HOMECARE_PORT(8080) HOMECARE_DB_PORT(13306) HOMECARE_RUN(~/.tb3/server: DB·사진·로그·pid) STREAM_BASE_URL(영상 주소)
HERE=$(cd "$(dirname "$0")" && pwd); SYS=$(cd "$HERE/../../homecare_system" && pwd)
PORT=${HOMECARE_PORT:-8080}; URL=http://127.0.0.1:$PORT
RUN=${HOMECARE_RUN:-$HOME/.tb3/server}; TOOLS=${TB3_TOOLS:-$HOME/tb3_tools}
MY=$TOOLS/mysql; MYPORT=${HOMECARE_DB_PORT:-13306}
JAR=$SYS/server/build/libs/homecare-0.0.1-SNAPSHOT.jar
umask 077; mkdir -p "$RUN"

say() { echo "[server] $*"; }
die() { echo "[server] 실패: $*" >&2; exit 1; }
responding() { curl -sf -m 2 -o /dev/null "$URL/api/web/config"; }
mine() { local p; p=$(cat "$RUN/$1.pid" 2>/dev/null); [ -n "$p" ] && kill -0 "$p" 2>/dev/null; }   # pid 파일은 끄면 비운다

find_java() {
  local c
  for c in "$JAVA_HOME" "$TOOLS/jdk21" "$HOME"/.jdks/*21* /usr/lib/jvm/*21*; do
    [ -x "$c/bin/javac" ] && "$c/bin/javac" -version 2>&1 | grep -q '^javac 21' && { export JAVA_HOME=$c; return 0; }
  done
  return 1
}

mysql_env() {
  MYLIB="$MY/usr/lib/x86_64-linux-gnu:$MY/lib/x86_64-linux-gnu"
  OPTS=(--no-defaults --basedir="$MY/usr" --datadir="$RUN/db" --tmpdir="$RUN/dbtmp" --lc-messages-dir="$MY/usr/share/mysql"
        --socket="$RUN/db.sock" --port="$MYPORT" --bind-address=127.0.0.1 --mysqlx=OFF --skip-log-bin --skip-name-resolve
        --secure-file-priv=NULL --pid-file="$RUN/mysqld.pid" --character-set-server=utf8mb4
        --collation-server=utf8mb4_unicode_ci --default-time-zone=+00:00 --innodb-buffer-pool-size=64M --max-connections=40)
}
sql() { LD_LIBRARY_PATH=$MYLIB "$MY/usr/bin/mysql" --no-defaults --default-character-set=utf8mb4 --socket="$RUN/db.sock" -uroot "$@"; }

local_db() {          # 사용자 권한 MySQL: 데이터는 $RUN/db, 127.0.0.1 에서만 접속
  mysql_env
  [ -s "$RUN/db.pass" ] || head -c 18 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$RUN/db.pass"
  if ! mine db; then
    mkdir -p "$RUN/dbtmp"
    if [ ! -f "$RUN/db.ready" ]; then
      say "DB 처음 만들기 (스키마·시드)"
      [ -d "$RUN/db" ] && mv "$RUN/db" "$RUN/db.broken.$(date +%s)"      # 만들다 만 데이터는 옆으로 옮겨 둠
      LD_LIBRARY_PATH=$MYLIB "$MY/usr/sbin/mysqld" "${OPTS[@]}" --initialize-insecure >"$RUN/db.log" 2>&1 \
        || die "DB 초기화 → $RUN/db.log"
    fi
    LD_LIBRARY_PATH=$MYLIB setsid nohup "$MY/usr/sbin/mysqld" "${OPTS[@]}" >>"$RUN/db.log" 2>&1 </dev/null &
    echo $! > "$RUN/db.pid"
    local i up=0
    for i in $(seq 1 100); do sql -e 'SELECT 1' >/dev/null 2>&1 && { up=1; break; }; mine db || break; sleep .2; done
    [ $up = 1 ] || { stop_one db; die "DB 가 안 뜸 → $RUN/db.log"; }
    if [ ! -f "$RUN/db.ready" ]; then
      { echo "CREATE DATABASE homecare CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
        echo "CREATE USER 'homecare'@'127.0.0.1' IDENTIFIED BY '$(cat "$RUN/db.pass")';"
        echo "GRANT ALL PRIVILEGES ON homecare.* TO 'homecare'@'127.0.0.1'; USE homecare;"
        cat "$SYS/infra/db/init/01_schema.sql"; echo; cat "$SYS/infra/db/init/02_seed.sql"
      } | sql >>"$RUN/db.log" 2>&1 || { stop_one db; die "스키마 넣기 → $RUN/db.log"; }
      touch "$RUN/db.ready"
    fi
  fi
  export DB_HOST=127.0.0.1 DB_PORT=$MYPORT DB_NAME=homecare DB_USERNAME=homecare DB_PASSWORD
  DB_PASSWORD=$(cat "$RUN/db.pass")
}

docker_db() {
  [ -f "$SYS/.env" ] || die "$SYS/.env 없음 (.env.example 을 복사해 DB 비밀번호를 적으세요)"
  (cd "$SYS" && docker compose up -d --wait) || die "docker MySQL"
  set -a; . "$SYS/.env"; set +a
  export DB_HOST=127.0.0.1 DB_PORT=3306 DB_NAME=$MYSQL_DATABASE DB_USERNAME=$MYSQL_USER DB_PASSWORD=$MYSQL_PASSWORD
}

build() {
  find_java || die "Java 21 없음 → bash tools/server/server.sh install"
  command -v npm >/dev/null || { [ -s "$HOME/.nvm/nvm.sh" ] && . "$HOME/.nvm/nvm.sh" >/dev/null; }
  if command -v npm >/dev/null; then
    say "관제 화면 빌드"
    (cd "$SYS/web" && { [ -d node_modules ] || npm ci --no-audit --no-fund; } && npm run build) >"$RUN/build.log" 2>&1 \
      || die "관제 화면 빌드 → $RUN/build.log"
  else
    say "경고: Node 없음 → 관제 화면 없이 API 만 빌드"
  fi
  say "서버 빌드 (처음엔 1~2분)"
  (cd "$SYS/server" && sh ./gradlew --console=plain bootJar) >>"$RUN/build.log" 2>&1 || die "서버 빌드 → $RUN/build.log"
}

stop_one() {
  local p i
  if mine "$1"; then
    p=$(cat "$RUN/$1.pid"); kill -TERM "$p" 2>/dev/null
    for i in $(seq 1 100); do kill -0 "$p" 2>/dev/null || break; sleep .1; done
    kill -0 "$p" 2>/dev/null && kill -9 "$p"
  fi
  : > "$RUN/$1.pid"
}

start() {
  if responding; then
    if mine app; then say "이미 켜져 있음 $URL"; else say "$URL 에 이미 떠 있는 서버를 그대로 씀"; fi
    return 0
  fi
  ss -ltn 2>/dev/null | grep -q "[:.]$PORT " && die "포트 $PORT 를 다른 프로그램이 쓰는 중 (ss -ltnp | grep $PORT)"
  if [ ! -f "$JAR" ] || [ -n "$(find "$SYS/server/src/main" "$SYS/server/build.gradle" "$SYS/web/src" "$SYS/web/index.html" \
                                 -path '*/resources/static' -prune -o -newer "$JAR" -type f -print -quit)" ]; then build; fi
  find_java || die "Java 21 없음 → bash tools/server/server.sh install"
  if [ -n "$DB_HOST" ]; then say "DB: $DB_HOST:${DB_PORT:-3306}"
  elif [ -x "$MY/usr/sbin/mysqld" ]; then local_db; say "DB: 127.0.0.1:$MYPORT ($RUN/db)"
  elif docker ps >/dev/null 2>&1; then docker_db; say "DB: docker homecare-mysql"
  else die "DB 없음 → bash tools/server/server.sh install (또는 docker / DB_HOST)"; fi
  local ip i; ip=$(hostname -I 2>/dev/null | awk '{print $1}')
  export STREAM_BASE_URL=${STREAM_BASE_URL:-http://${ip:-localhost}:8889}
  setsid nohup "$JAVA_HOME/bin/java" -Xmx512m -Duser.timezone=UTC -jar "$JAR" --server.port="$PORT" \
    --homecare.storage.capture-dir="$RUN/captures" >"$RUN/server.log" 2>&1 </dev/null &
  echo $! > "$RUN/app.pid"
  for i in $(seq 1 120); do
    responding && { say "준비 완료 $URL (관제 화면도 같은 주소, 영상 $STREAM_BASE_URL)"; return 0; }
    mine app || break
    sleep .5
  done
  stop_one app; stop_one db
  tail -5 "$RUN/server.log" >&2
  die "서버가 안 뜸 → $RUN/server.log"
}

install() {
  mkdir -p "$TOOLS"; local tmp d; tmp=$(mktemp -d)      # 받은 원본은 /tmp 에 남는다 (재부팅 때 정리됨)
  if find_java; then say "Java 21: $JAVA_HOME"; else
    say "JDK 21 받는 중 (약 200MB)"
    curl -fsSL --retry 3 -o "$tmp/jdk.tgz" "https://api.adoptium.net/v3/binary/latest/21/ga/linux/x64/jdk/hotspot/normal/eclipse" \
      || die "JDK 내려받기"
    mkdir "$tmp/jdk" && tar xzf "$tmp/jdk.tgz" -C "$tmp/jdk" --strip-components=1 && mv "$tmp/jdk" "$TOOLS/jdk21" || die "JDK 풀기"
  fi
  if [ -x "$MY/usr/sbin/mysqld" ]; then say "MySQL: $MY"; else
    say "MySQL 8.0 받는 중 (Ubuntu 패키지, 설치하지 않고 풀기만)"
    (cd "$tmp" && apt-get download mysql-server-core-8.0 mysql-client-core-8.0 libaio1 libevent-core-2.1-7 \
       libevent-pthreads-2.1-7 libmecab2 libprotobuf-lite23 >/dev/null) || die "MySQL 패키지 내려받기"
    mkdir "$tmp/mysql"
    for d in "$tmp"/*.deb; do dpkg-deb -x "$d" "$tmp/mysql" || die "$d 풀기"; done
    mv "$tmp/mysql" "$MY"
  fi
  mysql_env; LD_LIBRARY_PATH=$MYLIB "$MY/usr/sbin/mysqld" --version || die "mysqld 실행 안 됨"
  say "설치 끝"
}

case "$1" in
  start)   start ;;
  stop)    if mine app; then stop_one app; stop_one db; say "껐음"
           else
             stop_one db
             if responding; then say "$URL 서버는 이 스크립트가 켠 것이 아니라 그대로 둠"; exit 1; fi
             say "꺼져 있음"
           fi ;;
  status)  if responding; then say "응답함 $URL $(mine app && echo '(이 스크립트가 켬)')"; else say "응답 없음 $URL"; exit 1; fi ;;
  log)     tail -n 40 -F "$RUN/server.log" ;;
  build)   build ;;
  install) install ;;
  *)       sed -n '2,11p' "$0"; exit 2 ;;
esac
