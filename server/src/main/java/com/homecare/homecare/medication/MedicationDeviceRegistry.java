package com.homecare.homecare.medication;

import java.time.Clock;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;

import org.springframework.context.ApplicationEventPublisher;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import com.homecare.homecare.common.time.Times;
import com.homecare.homecare.medication.dto.MedicationDeviceView;
import com.homecare.homecare.medication.dto.MedicationHeartbeatRequest;
import com.homecare.homecare.notify.NotificationEvent;
import com.homecare.homecare.robot.ConnectionState;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;

/**
 * 약품 제어기 최신 상태. DB 에 두지 않고 메모리에만 둔다(2초마다 다시 오므로 서버 재시작 후 곧 채워진다).
 * 12/22 명세의 heartbeat 에는 boot_id·seq 가 없다. 제어기는 재시도 없이 차례로 보내므로 받은 순서대로 반영한다.
 * 10초/30초 연결 판정은 로봇과 같다.
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class MedicationDeviceRegistry {

    private static final Duration PUSH_INTERVAL = Duration.ofSeconds(2);

    private final ApplicationEventPublisher publisher;
    private final Clock clock;
    private final Map<String, Entry> entries = new HashMap<>();

    private static final class Entry {
        MedicationHeartbeatRequest last;
        LocalDateTime receivedAt;
        ConnectionState connection = ConnectionState.ONLINE;
        LocalDateTime lastPush;
    }

    public synchronized void update(MedicationHeartbeatRequest req, LocalDateTime now) {
        String id = req.controllerId();
        Entry e = entries.get(id);
        boolean isNew = e == null;
        if (isNew) {
            e = new Entry();
            entries.put(id, e);
            log.info("약품 제어기 첫 heartbeat controller={} state={}", id, req.state());
        }
        boolean important = isNew
                || e.connection != ConnectionState.ONLINE
                || !Objects.equals(e.last.state(), req.state())
                || !Objects.equals(e.last.currentJobId(), req.currentJobId())
                || !Objects.equals(e.last.devices(), req.devices());
        if (!isNew && e.connection != ConnectionState.ONLINE) {
            log.info("약품 제어기 재연결 controller={}", id);
        }
        if (!isNew && !Objects.equals(e.last.state(), req.state())) {
            log.info("약품 제어기 상태 {} → {} (job={})", e.last.state(), req.state(), req.currentJobId());
        }
        e.last = req;
        e.receivedAt = now;
        e.connection = ConnectionState.ONLINE;

        if (important || e.lastPush == null || Duration.between(e.lastPush, now).compareTo(PUSH_INTERVAL) >= 0) {
            e.lastPush = now;
            publish(id, e);
        }
    }

    public synchronized List<MedicationDeviceView> all() {
        return entries.entrySet().stream().map(en -> view(en.getKey(), en.getValue())).toList();
    }

    @Scheduled(fixedDelay = 2_000)
    public synchronized void evaluate() {
        LocalDateTime now = LocalDateTime.now(clock);
        entries.forEach((id, e) -> {
            ConnectionState next = ConnectionState.fromSilence(Duration.between(e.receivedAt, now));
            if (next != ConnectionState.ONLINE && next != e.connection) {
                log.warn("약품 제어기 연결 상태 변경 device={} {} → {}", id, e.connection, next);
                e.connection = next;
                publish(id, e);
            }
        });
    }

    private void publish(String deviceId, Entry e) {
        publisher.publishEvent(new NotificationEvent("medication_status", view(deviceId, e)));
    }

    private static MedicationDeviceView view(String deviceId, Entry e) {
        return new MedicationDeviceView(deviceId, e.connection.name().toLowerCase(), e.last.state(),
                e.last.currentJobId(), e.last.devices(), Times.toInstant(e.receivedAt));
    }
}
