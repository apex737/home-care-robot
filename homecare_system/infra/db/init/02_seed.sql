-- =====================================================================
-- 개발용 시드 데이터 (id 는 02 문서 예시에 맞춤)
-- 토큰 원문은 개발용이다. 바꾸려면 아래 문자열과 각 클라이언트 설정 파일을 같이 바꾼다.
--   tb3-01 : dev-tb3-01-token
--   med-01 : dev-med-01-token
-- =====================================================================

SET NAMES utf8mb4;
SET time_zone = '+00:00';

INSERT INTO devices (device_id, device_type, name, token_hash) VALUES
    ('tb3-01', 'ROBOT',      '터틀봇 1호',     SHA2('dev-tb3-01-token', 256)),
    ('med-01', 'MEDICATION', '약품 작업 제어기', SHA2('dev-med-01-token', 256));

INSERT INTO medication_schedules
    (device_id, medication_id, medication_name, quantity, storage_slot, destination, dose_time, days_of_week, enabled)
VALUES
    ('med-01', 'MED_A', '모형 약 A(빨강)', 1, 'A1', 'robot_basket', '08:00:00', NULL, 1),
    ('med-01', 'MED_B', '모형 약 B(노랑)', 1, 'A2', 'robot_basket', '18:00:00', NULL, 1);
