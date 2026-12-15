package com.homecare.homecare.capture.dto;

import java.time.OffsetDateTime;
import java.util.Map;

import com.homecare.homecare.event.dto.RobotEventRequest;
import com.homecare.homecare.robot.dto.HeartbeatRequest.Pose;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.PositiveOrZero;
import jakarta.validation.constraints.Size;

/**
 * POST /api/robot/captures 의 meta 파트 (JSON 문자열).
 * <pre>
 * {
 *   "event_id": "evt-20261211-0007", "capture_id": "6f1c2a7e-3b0d-4c55-9a1e-2d8f0b7c4e11",
 *   "robot_id": "tb3-01", "ts": "2026-12-11T13:06:14.800+09:00",
 *   "seq": 1, "total": null,
 *   "pose": {"x": 2.30, "y": 1.10, "yaw": -1.20}, "room": "bedroom",
 *   "detection": {"detected": true, "confidence": 0.87, "bbox": [212, 140, 498, 360]}
 * }
 * </pre>
 */
public record CaptureMeta(
        @NotBlank @Size(max = 64) @Pattern(regexp = RobotEventRequest.SAFE_ID) String eventId,
        @NotBlank @Size(max = 64) @Pattern(regexp = RobotEventRequest.SAFE_ID) String captureId,
        @NotBlank @Size(max = 50) String robotId,
        OffsetDateTime ts,
        @Positive Integer seq,
        @PositiveOrZero Integer total,
        @Valid Pose pose,
        @Size(max = 50) String room,
        Map<String, Object> detection) {
}
