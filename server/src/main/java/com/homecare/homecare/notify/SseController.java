package com.homecare.homecare.notify;

import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import lombok.RequiredArgsConstructor;

@RestController
@RequiredArgsConstructor
public class SseController {

    private final SseHub sseHub;

    /** 관제 화면 실시간 알림 구독. 예: curl -N localhost:8080/api/web/stream */
    @GetMapping(path = "/api/web/stream", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter stream() {
        return sseHub.subscribe();
    }
}
