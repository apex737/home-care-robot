-- =====================================================================
-- 홈케어 로봇 통합 관제 스키마
-- MySQL 8.4 / UTC / utf8mb4
-- 기준 문서: 02-기술스택·SW구조도·인터페이스 정의표 (12/11 변경표시본)
--
-- * docker-entrypoint-initdb.d 의 스크립트는 "빈 볼륨"으로 처음 뜰 때만 실행된다.
--   다시 적용: docker compose down -v && docker compose up -d
-- * 이 폴더의 .sql 은 컨테이너 안 mysql 사용자가 읽을 수 있어야 한다(644).
-- * DB 이름은 .env 의 MYSQL_DATABASE 를 따른다(USE 문 없음).
-- * 모든 시각 컬럼은 UTC. 로봇이 보낸 시각(ts)과 서버 수신 시각을 따로 저장한다.
-- * 중복 방지는 UNIQUE 제약. 같은 키·같은 내용이면 200, 같은 키·다른 내용이면 409.
-- * 서버 내부 상태값은 대문자, API 값(type, source 등)은 명세의 소문자 그대로 저장한다.
-- =====================================================================

SET NAMES utf8mb4;
SET time_zone = '+00:00';

-- ---------------------------------------------------------------------
-- 장비 (터틀봇 / 약품 제어기). 고정 토큰은 SHA-256 hex 로만 저장한다.
-- ---------------------------------------------------------------------
CREATE TABLE devices (
    id           BIGINT       NOT NULL AUTO_INCREMENT,
    device_id    VARCHAR(50)  NOT NULL COMMENT '외부 식별자 = robot_id 등. 예: tb3-01, med-01',
    device_type  VARCHAR(20)  NOT NULL COMMENT 'ROBOT | MEDICATION',
    name         VARCHAR(100) NOT NULL,
    token_hash   CHAR(64)     NOT NULL COMMENT 'Bearer 토큰의 SHA-256 hex(소문자)',
    enabled      TINYINT(1)   NOT NULL DEFAULT 1,
    created_at   DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    PRIMARY KEY (id),
    UNIQUE KEY uk_devices_device_id (device_id),
    UNIQUE KEY uk_devices_token_hash (token_hash),
    CONSTRAINT ck_devices_type CHECK (device_type IN ('ROBOT', 'MEDICATION'))
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 로봇 최신 상태 (로봇당 1행, heartbeat 마다 갱신)
-- 같은 boot_id 에서 seq 가 저장값 이하이면 덮어쓰지 않는다.
-- ---------------------------------------------------------------------
CREATE TABLE robot_latest_status (
    robot_id          VARCHAR(50) NOT NULL,
    boot_id           VARCHAR(64) NOT NULL,
    seq               BIGINT      NOT NULL,
    robot_ts          DATETIME(3) NULL     COMMENT 'heartbeat ts (UTC 변환)',
    mode              VARCHAR(20) NOT NULL COMMENT 'patrol | emergency | charging | idle | error',
    event_id          VARCHAR(64) NULL     COMMENT '응급 중일 때만',
    map_id            VARCHAR(50) NULL,
    pose_x            DOUBLE      NULL     COMMENT 'map 좌표계, m',
    pose_y            DOUBLE      NULL,
    pose_yaw          DOUBLE      NULL     COMMENT 'rad',
    room              VARCHAR(50) NULL,
    nav_state         VARCHAR(20) NULL     COMMENT 'idle | moving | arrived | failed',
    battery           DOUBLE      NULL     COMMENT '0~1',
    docked            TINYINT(1)  NULL     COMMENT 'HOME 대기 여부. 약 싣기 조건',
    payload           JSON        NOT NULL COMMENT '마지막으로 반영한 heartbeat 원문(person, modules 포함)',
    received_at       DATETIME(3) NOT NULL COMMENT '서버 수신 시각(연결 판정 기준)',
    connection_state  VARCHAR(20) NOT NULL DEFAULT 'ONLINE' COMMENT 'ONLINE | DELAYED(10s, 연결 확인 중) | OFFLINE(30s, 응답 없음)',
    state_changed_at  DATETIME(3) NOT NULL,
    PRIMARY KEY (robot_id),
    CONSTRAINT fk_rls_device FOREIGN KEY (robot_id) REFERENCES devices (device_id),
    CONSTRAINT ck_rls_conn CHECK (connection_state IN ('ONLINE', 'DELAYED', 'OFFLINE'))
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 사고 (event_id 하나 = 사고 하나)
-- 담당자 대응 상태(status)와 로봇 응급 모드 종료(robot_ended_at)는 별개.
-- 사진 실패나 emergency_ended 로 사고를 자동 해결하지 않는다.
-- ---------------------------------------------------------------------
CREATE TABLE incidents (
    id              BIGINT      NOT NULL AUTO_INCREMENT,
    robot_id        VARCHAR(50) NOT NULL,
    event_id        VARCHAR(64) NOT NULL,
    source          VARCHAR(20) NOT NULL COMMENT 'robot_camera | mmwave | watch | manual | simulation',
    severity        VARCHAR(20) NOT NULL COMMENT 'suspected | emergency | unknown (assessment_updated 로 갱신)',
    abnormal_type   VARCHAR(30) NOT NULL COMMENT 'fall_suspected | abnormal_posture | unresponsive | help_requested | unknown',
    status          VARCHAR(20) NOT NULL DEFAULT 'UNACKNOWLEDGED' COMMENT 'UNACKNOWLEDGED | ACKNOWLEDGED | RESPONDING | RESOLVED',
    map_id          VARCHAR(50) NULL,
    room            VARCHAR(50) NULL,
    target_x        DOUBLE      NULL COMMENT '경로 A 대상 좌표, 경로 B 는 null 허용',
    target_y        DOUBLE      NULL,
    stream_id       VARCHAR(100) NULL COMMENT 'emergency_started detail.stream_id (MediaMTX)',
    started_at      DATETIME(3) NOT NULL COMMENT 'emergency_started ts',
    robot_ended_at  DATETIME(3) NULL     COMMENT 'emergency_ended ts',
    resolved_at     DATETIME(3) NULL,
    created_at      DATETIME(3) NOT NULL,
    updated_at      DATETIME(3) NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uk_incidents_event (robot_id, event_id),
    KEY idx_incidents_status (status, created_at),
    CONSTRAINT fk_incidents_device FOREIGN KEY (robot_id) REFERENCES devices (device_id),
    CONSTRAINT ck_incidents_status CHECK (status IN ('UNACKNOWLEDGED', 'ACKNOWLEDGED', 'RESPONDING', 'RESOLVED'))
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 이벤트 메시지 원문. message_id = {event_id}-{nn}, nn 은 사고 안 순번(01부터).
-- 타임라인은 message_seq 로 정렬, 빠진 순번은 빈 칸.
-- ---------------------------------------------------------------------
CREATE TABLE event_messages (
    id            BIGINT      NOT NULL AUTO_INCREMENT,
    robot_id      VARCHAR(50) NOT NULL,
    message_id    VARCHAR(80) NOT NULL,
    event_id      VARCHAR(64) NOT NULL,
    message_seq   INT         NOT NULL COMMENT 'message_id 끝 번호 nn',
    type          VARCHAR(30) NOT NULL COMMENT 'emergency_started | arrived | nav_failed | person_found | person_not_found | assessment_updated | capture_done | emergency_ended',
    robot_ts      DATETIME(3) NOT NULL,
    payload       JSON        NOT NULL,
    payload_hash  CHAR(64)    NOT NULL COMMENT '중복 판정용 SHA-256',
    incident_id   BIGINT      NULL,
    received_at   DATETIME(3) NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uk_event_messages (robot_id, message_id),
    KEY idx_event_messages_incident (incident_id, message_seq),
    CONSTRAINT fk_em_device   FOREIGN KEY (robot_id)    REFERENCES devices (device_id),
    CONSTRAINT fk_em_incident FOREIGN KEY (incident_id) REFERENCES incidents (id)
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 사진. 미등록 event_id 는 422 로 거절하므로 incident_id 는 NOT NULL.
-- 이미지는 파일 스토리지, DB 에는 메타데이터와 저장 키만.
-- ---------------------------------------------------------------------
CREATE TABLE captures (
    id            BIGINT       NOT NULL AUTO_INCREMENT,
    robot_id      VARCHAR(50)  NOT NULL,
    capture_id    VARCHAR(64)  NOT NULL COMMENT '로봇이 만든 UUID',
    event_id      VARCHAR(64)  NOT NULL,
    incident_id   BIGINT       NOT NULL,
    capture_seq   INT          NULL     COMMENT 'meta.seq (1부터)',
    storage_key   VARCHAR(255) NOT NULL COMMENT 'capture-dir 기준 상대 경로',
    content_type  VARCHAR(50)  NOT NULL,
    size_bytes    INT          NOT NULL,
    width         INT          NULL,
    height        INT          NULL,
    sha256        CHAR(64)     NOT NULL COMMENT '중복 판정용(이미지)',
    meta          JSON         NOT NULL COMMENT 'meta 원문(pose, room, detection 등)',
    robot_ts      DATETIME(3)  NULL,
    received_at   DATETIME(3)  NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uk_captures (robot_id, capture_id),
    KEY idx_captures_incident (incident_id, capture_seq),
    CONSTRAINT fk_cap_device   FOREIGN KEY (robot_id)    REFERENCES devices (device_id),
    CONSTRAINT fk_cap_incident FOREIGN KEY (incident_id) REFERENCES incidents (id)
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 로봇 명령. heartbeat 응답에 1개씩 싣는다. 외부 command_id = 'cmd-' + 3자리 이상 id
-- PENDING → SENT → COMPLETED / FAILED / EXPIRED
-- 결과는 heartbeat 의 command_result 로 받고, 그 heartbeat 응답에 ack_command_id.
-- ---------------------------------------------------------------------
CREATE TABLE robot_commands (
    id              BIGINT       NOT NULL AUTO_INCREMENT,
    robot_id        VARCHAR(50)  NOT NULL,
    command_type    VARCHAR(40)  NOT NULL COMMENT 'END_EMERGENCY | SIMULATE_MMWAVE',
    event_id        VARCHAR(64)  NULL     COMMENT '대상 사고. simulate_mmwave 는 null',
    incident_id     BIGINT       NULL,
    parameters      JSON         NULL,
    status          VARCHAR(20)  NOT NULL DEFAULT 'PENDING',
    error           VARCHAR(100) NULL     COMMENT 'command_result.error (예: busy_emergency)',
    created_at      DATETIME(3)  NOT NULL,
    first_sent_at   DATETIME(3)  NULL,
    last_sent_at    DATETIME(3)  NULL,
    send_count      INT          NOT NULL DEFAULT 0,
    finished_at     DATETIME(3)  NULL,
    acked_at        DATETIME(3)  NULL     COMMENT '마지막으로 ack_command_id 를 실은 시각',
    expires_at      DATETIME(3)  NOT NULL,
    PRIMARY KEY (id),
    KEY idx_cmd_robot_status (robot_id, status),
    CONSTRAINT fk_cmd_device   FOREIGN KEY (robot_id)    REFERENCES devices (device_id),
    CONSTRAINT fk_cmd_incident FOREIGN KEY (incident_id) REFERENCES incidents (id),
    CONSTRAINT ck_cmd_status CHECK (status IN ('PENDING', 'SENT', 'COMPLETED', 'FAILED', 'EXPIRED'))
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 복약 일정. dose_time 은 현지 시각(KST) 기준 — 실행 키 계산 시 주의.
-- ---------------------------------------------------------------------
CREATE TABLE medication_schedules (
    id               BIGINT       NOT NULL AUTO_INCREMENT,
    device_id        VARCHAR(50)  NOT NULL COMMENT '약품 제어기 device_id',
    medication_id    VARCHAR(50)  NOT NULL COMMENT '모형 약 식별자(색과 매핑). 예: MED_A',
    medication_name  VARCHAR(100) NOT NULL,
    quantity         INT          NOT NULL DEFAULT 1,
    storage_slot     VARCHAR(20)  NOT NULL COMMENT '예: A1',
    destination      VARCHAR(50)  NOT NULL COMMENT '예: evening_tray',
    dose_time        TIME         NOT NULL COMMENT 'KST',
    days_of_week     VARCHAR(27)  NULL     COMMENT 'MON,TUE,... / NULL 이면 매일',
    enabled          TINYINT(1)   NOT NULL DEFAULT 1,
    created_at       DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    PRIMARY KEY (id),
    CONSTRAINT fk_ms_device FOREIGN KEY (device_id) REFERENCES devices (device_id)
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- 복약 준비 작업. 외부 job_id = 'med-job-' + 3자리 이상 id
-- run_key = {schedule_id}:{YYYY-MM-DD}:{HH:MM} (KST, 수동이면 manual:{uuid})
-- 물리 동작 실패 시 자동 재실행하지 않는다.
-- ---------------------------------------------------------------------
CREATE TABLE medication_jobs (
    id              BIGINT       NOT NULL AUTO_INCREMENT,
    device_id       VARCHAR(50)  NOT NULL,
    schedule_id     BIGINT       NULL,
    run_key         VARCHAR(100) NOT NULL,
    medication_id   VARCHAR(50)  NOT NULL,
    quantity        INT          NOT NULL DEFAULT 1,
    storage_slot    VARCHAR(20)  NOT NULL,
    destination     VARCHAR(50)  NOT NULL,
    scheduled_at    DATETIME(3)  NOT NULL COMMENT 'UTC',
    status          VARCHAR(20)  NOT NULL DEFAULT 'SCHEDULED' COMMENT 'SCHEDULED | PREPARING | PREPARED | FAILED',
    last_step       VARCHAR(20)  NULL     COMMENT 'picking | conveying | arrived | placing | done',
    error           VARCHAR(255) NULL,
    created_at      DATETIME(3)  NOT NULL,
    dispatched_at   DATETIME(3)  NULL     COMMENT 'heartbeat 응답에 처음 실은 시각',
    started_at      DATETIME(3)  NULL,
    finished_at     DATETIME(3)  NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uk_medication_jobs_run_key (run_key),
    KEY idx_mj_device_status (device_id, status),
    CONSTRAINT fk_mj_device   FOREIGN KEY (device_id)   REFERENCES devices (device_id),
    CONSTRAINT fk_mj_schedule FOREIGN KEY (schedule_id) REFERENCES medication_schedules (id),
    CONSTRAINT ck_mj_status CHECK (status IN ('SCHEDULED', 'PREPARING', 'PREPARED', 'FAILED'))
) ENGINE = InnoDB;

CREATE TABLE medication_job_events (
    id            BIGINT       NOT NULL AUTO_INCREMENT,
    job_id        BIGINT       NOT NULL COMMENT 'medication_jobs.id (외부 job_id 를 풀어서 저장)',
    event_seq     INT          NOT NULL,
    step          VARCHAR(20)  NOT NULL COMMENT 'picking | conveying | arrived | placing | done',
    status        VARCHAR(20)  NOT NULL COMMENT '값은 약품 API 확정 때 정함',
    error         VARCHAR(255) NULL,
    detail        JSON         NULL     COMMENT '색 판별 결과 등(형식 미정)',
    robot_ts      DATETIME(3)  NULL,
    payload_hash  CHAR(64)     NOT NULL,
    received_at   DATETIME(3)  NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uk_mje (job_id, event_seq),
    CONSTRAINT fk_mje_job FOREIGN KEY (job_id) REFERENCES medication_jobs (id)
) ENGINE = InnoDB;

-- ---------------------------------------------------------------------
-- (포함 범위) 활동 관찰 그래프용 표본. heartbeat person 에서 적재.
-- detected: 관찰 불가 null, 유효 관찰에서 미발견 false(외출의 증거 아님).
-- ---------------------------------------------------------------------
CREATE TABLE activity_samples (
    id                   BIGINT      NOT NULL AUTO_INCREMENT,
    robot_id             VARCHAR(50) NOT NULL,
    observed_at          DATETIME(3) NOT NULL,
    detected             TINYINT(1)  NULL,
    confidence           DOUBLE      NULL,
    room                 VARCHAR(50) NULL,
    posture              VARCHAR(20) NULL COMMENT 'standing | sitting | lying | unknown',
    activity             VARCHAR(20) NULL COMMENT 'moving | stationary | unknown',
    observation_quality  VARCHAR(20) NULL COMMENT 'valid | occluded | unavailable',
    PRIMARY KEY (id),
    KEY idx_activity_robot_time (robot_id, observed_at),
    CONSTRAINT fk_act_device FOREIGN KEY (robot_id) REFERENCES devices (device_id)
) ENGINE = InnoDB;
