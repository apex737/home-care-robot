-- 12/15 인계(HOME 대기 운영): heartbeat 의 docked 저장
-- 이미 만든 DB 에 적용:
--   docker exec -i homecare-mysql sh -c 'mysql -uroot -p"$MYSQL_ROOT_PASSWORD" "$MYSQL_DATABASE"' < infra/db/migrations/2026-12-15_add_docked.sql
-- 새로 만드는 DB(down -v)는 01_schema.sql 에 이미 들어 있으므로 필요 없음
ALTER TABLE robot_latest_status
    ADD COLUMN docked TINYINT(1) NULL COMMENT 'HOME 대기 여부. 약 싣기 조건' AFTER battery;
