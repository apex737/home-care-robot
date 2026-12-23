package com.homecare.homecare.event.dto;

/** events 성공 응답. 중복 재전송에도 같은 본문을 돌려준다. */
public record EventAck(String messageId, String eventId) {
}
