package com.homecare.homecare.robot;

import java.time.Clock;
import java.time.Duration;
import java.time.LocalDateTime;

import org.springframework.context.ApplicationEventPublisher;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import com.homecare.homecare.notify.NotificationEvent;
import com.homecare.homecare.robot.dto.RobotConnectionNotification;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;

/**
 * 2초마다 마지막 수신 시각을 보고 연결 상태를 내린다.
 * 10초 무응답 → DELAYED(연결 확인 중), 30초 → OFFLINE(응답 없음). ONLINE 복귀는 heartbeat 수신 시 처리.
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class RobotConnectionMonitor {

    private final RobotLatestStatusRepository statusRepository;
    private final ApplicationEventPublisher publisher;
    private final Clock clock;

    @Scheduled(fixedDelay = 2_000)
    public void evaluate() {
        LocalDateTime now = LocalDateTime.now(clock);
        for (RobotLatestStatus s : statusRepository.findAll()) {
            ConnectionState next = ConnectionState.fromSilence(Duration.between(s.getReceivedAt(), now));
            if (next == ConnectionState.ONLINE || next == s.getConnectionState()) {
                continue;
            }
            int updated = statusRepository.downgradeConnection(s.getRobotId(), next, now, s.getReceivedAt());
            if (updated == 1) {
                log.warn("로봇 연결 상태 변경 robot={} {} → {}", s.getRobotId(), s.getConnectionState(), next);
                publisher.publishEvent(new NotificationEvent("robot_connection",
                        new RobotConnectionNotification(s.getRobotId(), next.name().toLowerCase())));
            }
        }
    }
}
