package com.homecare.homecare.robot.dto;

import java.time.OffsetDateTime;
import java.util.Map;

import jakarta.validation.Valid;
import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.PositiveOrZero;
import jakarta.validation.constraints.Size;

/**
 * POST /api/robot/heartbeat 요청 (02 문서 3-2). 1~2초 주기, 재전송 없음.
 *
 * <pre>
 * {
 *   "robot_id": "tb3-01", "boot_id": "b7c1", "seq": 1842,
 *   "ts": "2026-12-11T13:05:02.120+09:00",
 *   "mode": "patrol", "event_id": null, "map_id": "home-01",
 *   "pose": {"x": 1.42, "y": -0.35, "yaw": 1.57},
 *   "room": "living", "nav_state": "moving", "battery": 0.82,
 *   "docked": true, "medication": {"command_id": "cmd-012", "state": "delivered"},
 *   "person": {...}, "modules": {...},
 *   "command_result": {"command_id": "cmd-001", "status": "completed", "error": null}
 * }
 * </pre>
 * person, modules 는 해석하지 않고 원문(payload)으로 저장한다. 정의되지 않은 필드는 무시한다.
 */
public record HeartbeatRequest(
        @NotBlank @Size(max = 50) String robotId,
        @NotBlank @Size(max = 64) String bootId,
        @NotNull @PositiveOrZero Long seq,
        OffsetDateTime ts,
        @NotNull @Pattern(regexp = "patrol|emergency|charging|idle|error") String mode,
        @Size(max = 64) String eventId,
        @Size(max = 50) String mapId,
        @Valid Pose pose,
        @Size(max = 50) String room,
        @Pattern(regexp = "idle|moving|arrived|failed") String navState,
        @DecimalMin("0.0") @DecimalMax("1.0") Double battery,
        Boolean docked,
        @Valid MedicationDelivery medication,
        Map<String, Object> person,
        Map<String, Object> modules,
        @Valid CommandResult commandResult) {

    /**
     * 복약 배달 진행(12/15 인계). 마지막 값을 다음 배달까지 매 heartbeat 에 계속 싣는다.
     * state: delivering | delivered | person_not_seen | aborted
     */
    public record MedicationDelivery(
            @Size(max = 50) String commandId,
            @Pattern(regexp = "delivering|delivered|person_not_seen|aborted") String state) {
    }

    /** 위치 추정 불가 시 pose 자체가 null */
    public record Pose(@NotNull Double x, @NotNull Double y, Double yaw) {
    }

    /** 직전 명령 결과. 서버가 ack_command_id 를 줄 때까지 매 heartbeat 에 다시 보낸다. */
    public record CommandResult(
            @NotBlank @Size(max = 50) String commandId,
            @NotNull @Pattern(regexp = "completed|failed") String status,
            @Size(max = 100) String error) {

        public boolean succeeded() {
            return "completed".equals(status);
        }
    }
}
