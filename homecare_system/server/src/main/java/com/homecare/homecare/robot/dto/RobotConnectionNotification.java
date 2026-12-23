package com.homecare.homecare.robot.dto;

/** SSE robot_connection: online / delayed(연결 확인 중) / offline(응답 없음) */
public record RobotConnectionNotification(String robotId, String state) {
}
