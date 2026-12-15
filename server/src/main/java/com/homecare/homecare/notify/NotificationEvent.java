package com.homecare.homecare.notify;

/**
 * 관제 화면에 SSE 로 보낼 알림. ApplicationEventPublisher 로 발행하면
 * 트랜잭션 커밋 뒤에 {@link SseHub} 가 모든 구독자에게 보낸다.
 *
 * @param name SSE event 이름 (incident_created, incident_updated, event_added, capture_added,
 *             robot_connection, command_result)
 * @param data JSON 으로 직렬화될 본문
 */
public record NotificationEvent(String name, Object data) {
}
