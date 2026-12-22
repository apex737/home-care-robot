-- 약품 제어기 ↔ 서버 연동 명세(12/22) 반영
--  * 약은 모두 터틀봇 바구니로 (destination = robot_basket)
--  * MED_B 는 노랑 블록, 보관 슬롯 A2 (허용 슬롯: A1, A2)
-- 적용: docker exec -i homecare-mysql sh -c 'mysql -uroot -p"$MYSQL_ROOT_PASSWORD" "$MYSQL_DATABASE"' < infra/db/migrations/2026-12-22_medication_spec.sql
SET NAMES utf8mb4;
UPDATE medication_schedules SET destination = 'robot_basket';
UPDATE medication_schedules SET medication_name = '모형 약 A(빨강)', storage_slot = 'A1' WHERE medication_id = 'MED_A';
UPDATE medication_schedules SET medication_name = '모형 약 B(노랑)', storage_slot = 'A2' WHERE medication_id = 'MED_B';
