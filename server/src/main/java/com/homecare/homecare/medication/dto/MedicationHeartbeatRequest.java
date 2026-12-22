package com.homecare.homecare.medication.dto;

import java.time.OffsetDateTime;
import java.util.Map;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/**
 * POST /api/medication/heartbeat (2초 주기, 재시도 없음). 약품 제어기 ↔ 서버 연동 명세(12/22) 기준.
 * <pre>
 * {
 *   "controller_id": "med-01", "ts": "2026-12-22T11:40:02.123+09:00",
 *   "state": "running",                     // idle | running | waiting_robot | error
 *   "current_job_id": "med-job-001",        // 없으면 null
 *   "devices": {"soarm": "ok", "conveyor": "ok", "camera": "ok", "dobot": "ok"}   // ok | error | unknown
 * }
 * </pre>
 */
public record MedicationHeartbeatRequest(
        @NotBlank @Size(max = 50) String controllerId,
        OffsetDateTime ts,
        @NotNull @Pattern(regexp = "idle|running|waiting_robot|error") String state,
        @Size(max = 50) String currentJobId,
        Map<String, String> devices) {
}
