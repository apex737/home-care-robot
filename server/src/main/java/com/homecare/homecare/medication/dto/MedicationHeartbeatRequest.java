package com.homecare.homecare.medication.dto;

import java.time.OffsetDateTime;
import java.util.Map;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.PositiveOrZero;
import jakarta.validation.constraints.Size;

/**
 * POST /api/medication/heartbeat (2초 주기, 재전송 없음). 필드는 서버·약품 담당이 정함.
 * <pre>
 * {
 *   "device_id": "med-01", "boot_id": "a1f3", "seq": 120, "ts": "2026-12-14T18:00:02+09:00",
 *   "state": "idle",                       // idle | busy | error | estop
 *   "current_job_id": null,                // 실행 중이면 "med-job-001"
 *   "adapter": "mock",                     // mock | robodk | real
 *   "devices": {"dobot": "ok", "conveyor": "ok", "so_arm": "ok", "camera": "ok"}   // ok | error | disconnected | unknown
 * }
 * </pre>
 */
public record MedicationHeartbeatRequest(
        @NotBlank @Size(max = 50) String deviceId,
        @NotBlank @Size(max = 64) String bootId,
        @NotNull @PositiveOrZero Long seq,
        OffsetDateTime ts,
        @NotNull @Pattern(regexp = "idle|busy|error|estop") String state,
        @Size(max = 50) String currentJobId,
        @Pattern(regexp = "mock|robodk|real") String adapter,
        Map<String, String> devices) {
}
