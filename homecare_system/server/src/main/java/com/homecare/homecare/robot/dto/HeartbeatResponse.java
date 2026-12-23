package com.homecare.homecare.robot.dto;

import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;

import com.fasterxml.jackson.annotation.JsonValue;

/**
 * POST /api/robot/heartbeat 응답 (02 문서 "서버 → 로봇 명령").
 * 명세의 JSON 모양을 그대로 내기 위해 Map 으로 만든다.
 *
 * <pre>
 * 명령 없음      {"command": "none"}
 * 명령 없음+확인  {"command": "none", "ack_command_id": "cmd-001"}
 * 명령 있음      {"command_id": "cmd-002", "command": "simulate_mmwave", "event_id": null,
 *                "expires_at": "...", "parameters": {"x": 2.4, "y": 1.05}}
 * </pre>
 * 명령이 있을 때도 직전 결과에 대한 ack_command_id 가 함께 실릴 수 있다.
 */
public final class HeartbeatResponse {

    private final Map<String, Object> body = new LinkedHashMap<>();

    private HeartbeatResponse() {
    }

    public static HeartbeatResponse none(String ackCommandId) {
        HeartbeatResponse r = new HeartbeatResponse();
        r.body.put("command", "none");
        r.putAck(ackCommandId);
        return r;
    }

    public static HeartbeatResponse command(String commandId, String command, String eventId, Instant expiresAt,
                                            Object parameters, String ackCommandId) {
        HeartbeatResponse r = new HeartbeatResponse();
        r.body.put("command_id", commandId);
        r.body.put("command", command);
        r.body.put("event_id", eventId);
        r.body.put("expires_at", expiresAt);
        r.body.put("parameters", parameters);
        r.putAck(ackCommandId);
        return r;
    }

    private void putAck(String ackCommandId) {
        if (ackCommandId != null) {
            body.put("ack_command_id", ackCommandId);
        }
    }

    @JsonValue
    public Map<String, Object> body() {
        return body;
    }
}
