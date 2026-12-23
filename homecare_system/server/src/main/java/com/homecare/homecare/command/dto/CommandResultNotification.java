package com.homecare.homecare.command.dto;

/** SSE command_result: 로봇이 명령 결과를 처음 보고했을 때 관제에 알림 */
public record CommandResultNotification(
        String commandId,
        String robotId,
        String command,
        String eventId,
        String status,
        String error) {
}
