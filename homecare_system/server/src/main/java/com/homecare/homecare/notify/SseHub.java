package com.homecare.homecare.notify;

import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;

import org.springframework.context.event.ContextClosedEvent;
import org.springframework.context.event.EventListener;
import org.springframework.http.MediaType;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.event.TransactionalEventListener;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import lombok.extern.slf4j.Slf4j;

/**
 * 관제 화면 SSE 구독자 관리와 알림 전송.
 * 트랜잭션 안에서 발행된 알림은 커밋된 뒤에만 나간다(롤백된 사고가 화면에 뜨지 않게).
 * 트랜잭션 밖(스케줄러)에서 발행된 알림은 바로 나간다.
 */
@Slf4j
@Component
public class SseHub {

    private final List<SseEmitter> emitters = new CopyOnWriteArrayList<>();

    public SseEmitter subscribe() {
        SseEmitter emitter = new SseEmitter(0L); // 시간 제한 없음
        emitters.add(emitter);
        emitter.onCompletion(() -> emitters.remove(emitter));
        emitter.onTimeout(() -> emitters.remove(emitter));
        emitter.onError(e -> emitters.remove(emitter));
        send(emitter, "connected", Map.of("subscribers", emitters.size()));
        log.info("SSE 구독 추가, 현재 {}명", emitters.size());
        return emitter;
    }

    @TransactionalEventListener(fallbackExecution = true)
    public void onNotification(NotificationEvent event) {
        for (SseEmitter emitter : emitters) {
            send(emitter, event.name(), event.data());
        }
    }

    /**
     * 10초마다 ping 이벤트. 서버 쪽은 끊긴 구독자를 정리하고, 화면 쪽은 25초 동안 아무것도 못 받으면
     * 연결이 죽은 것으로 보고 스스로 다시 연결한다(프록시가 끊긴 연결을 열어 둔 채 두는 경우 대비).
     */
    @Scheduled(fixedDelay = 10_000)
    public void keepAlive() {
        Map<String, Object> ping = Map.of("server_time", Instant.now().toString());
        for (SseEmitter emitter : emitters) {
            send(emitter, "ping", ping);
        }
    }

    /**
     * 서버 종료가 시작되면(웹 서버가 요청을 기다리기 전) 연결을 정상 종료한다.
     * 열린 SSE 때문에 종료가 늦어지지 않고, 화면은 바로 재연결을 시작한다.
     */
    @EventListener(ContextClosedEvent.class)
    public void closeAll() {
        for (SseEmitter emitter : emitters) {
            try {
                emitter.complete();
            } catch (Exception ignored) {
                // 이미 끊긴 연결
            }
        }
        emitters.clear();
    }

    private void send(SseEmitter emitter, String name, Object data) {
        try {
            emitter.send(SseEmitter.event().name(name).data(data, MediaType.APPLICATION_JSON));
        } catch (Exception e) {
            emitters.remove(emitter);
        }
    }
}
