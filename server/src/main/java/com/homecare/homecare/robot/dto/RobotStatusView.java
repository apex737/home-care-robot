package com.homecare.homecare.robot.dto;

import java.time.Instant;

import com.homecare.homecare.common.time.Times;
import com.homecare.homecare.robot.RobotLatestStatus;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

/** 관제 화면 로봇 상태 카드 (GET /api/web/robots, SSE robot_status) */
public record RobotStatusView(
        String robotId,
        String connectionState,
        String mode,
        String eventId,
        String mapId,
        Double poseX,
        Double poseY,
        Double poseYaw,
        String room,
        String navState,
        Double battery,
        Boolean docked,
        JsonNode medication,
        JsonNode person,
        JsonNode modules,
        Instant robotTs,
        Instant receivedAt) {

    public static RobotStatusView from(RobotLatestStatus s, ObjectMapper objectMapper) {
        JsonNode payload = objectMapper.readTree(s.getPayload());
        return new RobotStatusView(
                s.getRobotId(), s.getConnectionState().name().toLowerCase(), s.getMode(), s.getEventId(),
                s.getMapId(), s.getPoseX(), s.getPoseY(), s.getPoseYaw(), s.getRoom(), s.getNavState(),
                s.getBattery(), s.getDocked(), payload.get("medication"), payload.get("person"), payload.get("modules"),
                Times.toInstant(s.getRobotTs()), Times.toInstant(s.getReceivedAt()));
    }
}
