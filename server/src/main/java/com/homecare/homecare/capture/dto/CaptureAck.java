package com.homecare.homecare.capture.dto;

/** captures 성공 응답. 중복 재전송에도 같은 본문. */
public record CaptureAck(String captureId, String eventId) {
}
