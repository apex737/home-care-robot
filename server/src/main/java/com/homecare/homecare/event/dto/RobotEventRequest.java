package com.homecare.homecare.event.dto;

import java.time.OffsetDateTime;
import java.util.Map;

import com.homecare.homecare.robot.dto.HeartbeatRequest.Pose;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/**
 * POST /api/robot/events 요청 (02 문서 3-2).
 * 형식 검사는 여기서, type 별 필수 필드 검사는 EventService 에서 한다.
 *
 * <pre>
 * {
 *   "event_id": "evt-20261211-0007", "message_id": "evt-20261211-0007-01",
 *   "robot_id": "tb3-01", "ts": "2026-12-11T13:06:10.500+09:00",
 *   "type": "emergency_started", "source": "robot_camera",
 *   "severity": "emergency", "abnormal_type": "fall_suspected",
 *   "mode": "emergency", "map_id": "home-01",
 *   "pose": {"x": 2.10, "y": 0.85, "yaw": -0.40}, "room": "bedroom", "target": null,
 *   "evidence": {"posture": "lying", "surface": "floor", "activity": "stationary", "voice_response": "unknown"},
 *   "detail": null
 * }
 * </pre>
 */
public record RobotEventRequest(
        @NotBlank @Size(max = 64) @Pattern(regexp = SAFE_ID) String eventId,
        @NotBlank @Size(max = 80) String messageId,
        @NotBlank @Size(max = 50) String robotId,
        @NotNull OffsetDateTime ts,
        @NotNull @Pattern(regexp = TYPES) String type,
        @Pattern(regexp = "robot_camera|mmwave|watch|manual|simulation|activity_alarm") String source,
        @Pattern(regexp = "suspected|emergency|unknown") String severity,
        @Pattern(regexp = "fall_suspected|abnormal_posture|unresponsive|help_requested|unknown") String abnormalType,
        @Pattern(regexp = "patrol|emergency|charging|idle|error") String mode,
        @Size(max = 50) String mapId,
        @Valid Pose pose,
        @Size(max = 50) String room,
        @Valid Target target,
        Map<String, Object> evidence,
        Map<String, Object> detail) {

    /** 파일 경로에도 쓰이므로 영문·숫자·. _ - 만 허용 */
    public static final String SAFE_ID = "[A-Za-z0-9._-]+";

    public static final String TYPES = "emergency_started|arrived|nav_failed|person_found|person_not_found"
            + "|assessment_updated|capture_done|emergency_ended";

    public record Target(@NotNull Double x, @NotNull Double y) {
    }
}
