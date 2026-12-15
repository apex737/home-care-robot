package com.homecare.homecare.robot;

import java.time.Clock;
import java.time.Duration;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.util.Map;
import java.util.Objects;
import java.util.concurrent.ConcurrentHashMap;

import org.springframework.context.ApplicationEventPublisher;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.homecare.homecare.activity.ActivityService;
import com.homecare.homecare.command.CommandIds;
import com.homecare.homecare.command.RobotCommand;
import com.homecare.homecare.command.RobotCommandService;
import com.homecare.homecare.common.auth.AuthenticatedDevice;
import com.homecare.homecare.common.error.ApiException;
import com.homecare.homecare.notify.NotificationEvent;
import com.homecare.homecare.robot.dto.HeartbeatRequest;
import com.homecare.homecare.robot.dto.HeartbeatResponse;
import com.homecare.homecare.robot.dto.RobotConnectionNotification;
import com.homecare.homecare.robot.dto.RobotStatusView;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import tools.jackson.databind.ObjectMapper;

@Slf4j
@Service
@RequiredArgsConstructor
public class RobotHeartbeatService {

    /** 관제 화면에 로봇 상태를 보내는 최소 간격. 모드·이동 상태·사고가 바뀌면 바로 보낸다. */
    private static final Duration STATUS_PUSH_INTERVAL = Duration.ofSeconds(2);

    private final RobotLatestStatusRepository statusRepository;
    private final RobotCommandService commandService;
    private final ActivityService activityService;
    private final ObjectMapper objectMapper;
    private final ApplicationEventPublisher publisher;
    private final Clock clock;

    private final Map<String, LocalDateTime> lastStatusPush = new ConcurrentHashMap<>();
    private final Map<String, String> lastDelivery = new ConcurrentHashMap<>();

    /**
     * 1) 최신 상태 갱신 (같은 boot_id 의 오래된 seq 는 무시)
     * 2) command_result 가 있으면 반영하고, 이 응답에 ack_command_id 로 확인
     * 3) 결과가 아직 안 온 명령 중 가장 오래된 1개를 실음 (결과가 올 때까지 매번 같은 명령)
     */
    @Transactional
    public HeartbeatResponse handle(AuthenticatedDevice device, HeartbeatRequest req) {
        if (!device.deviceId().equals(req.robotId())) {
            throw ApiException.forbidden("ROBOT_ID_MISMATCH", "토큰의 로봇과 robot_id 가 다릅니다.");
        }

        LocalDateTime now = LocalDateTime.now(clock);
        String payload = objectMapper.writeValueAsString(req);
        if (updateStatus(req, payload, now)) {
            activityService.record(req.robotId(), req.person(), req.docked(), now);   // 오래된 seq 는 표본에서도 제외
            publishDeliveryChange(req);
        }

        // 오래된 seq 여도 결과 반영·명령 전달은 한다(로봇이 살아 있다는 뜻이므로)
        String ackCommandId = req.commandResult() == null
                ? null
                : commandService.applyResult(req.robotId(), req.commandResult(), now);

        return commandService.nextForDelivery(req.robotId(), now)
                .map(c -> toResponse(c, ackCommandId))
                .orElseGet(() -> HeartbeatResponse.none(ackCommandId));
    }

    /** @return 최신 상태에 반영했으면 true (오래된 seq 면 false) */
    private boolean updateStatus(HeartbeatRequest req, String payload, LocalDateTime now) {
        RobotLatestStatus status = statusRepository.findForUpdate(req.robotId()).orElse(null);
        boolean important;

        if (status == null) {
            status = statusRepository.save(RobotLatestStatus.first(req, payload, now));
            log.info("로봇 첫 heartbeat robot={} boot={}", req.robotId(), req.bootId());
            important = true;
        } else {
            String prevMode = status.getMode();
            String prevNav = status.getNavState();
            String prevEvent = status.getEventId();
            if (!status.apply(req, payload, now)) {
                log.debug("오래된 heartbeat 무시 robot={} boot={} seq={}", req.robotId(), req.bootId(), req.seq());
                return false;
            }
            if (status.wasReconnected(now)) {
                log.info("로봇 재연결 robot={} boot={}", req.robotId(), req.bootId());
                publisher.publishEvent(new NotificationEvent("robot_connection",
                        new RobotConnectionNotification(req.robotId(), "online")));
            }
            important = !Objects.equals(prevMode, status.getMode())
                    || !Objects.equals(prevNav, status.getNavState())
                    || !Objects.equals(prevEvent, status.getEventId());
        }

        LocalDateTime last = lastStatusPush.get(req.robotId());
        if (important || last == null || Duration.between(last, now).compareTo(STATUS_PUSH_INTERVAL) >= 0) {
            lastStatusPush.put(req.robotId(), now);
            publisher.publishEvent(new NotificationEvent("robot_status", RobotStatusView.from(status, objectMapper)));
        }
        return true;
    }

    /** 복약 배달 상태: (command_id, state) 가 바뀔 때만 알림(같은 값이 매 heartbeat 에 실려 오므로) */
    private void publishDeliveryChange(HeartbeatRequest req) {
        HeartbeatRequest.MedicationDelivery m = req.medication();
        if (m == null || m.commandId() == null || m.state() == null) {
            return;
        }
        String key = m.commandId() + "|" + m.state();
        if (key.equals(lastDelivery.put(req.robotId(), key))) {
            return;
        }
        log.info("복약 배달 robot={} {} {}", req.robotId(), m.commandId(), m.state());
        publisher.publishEvent(new NotificationEvent("medication_delivery",
                new DeliveryNotification(req.robotId(), m.commandId(), m.state(),
                        commandService.jobIdOfReminder(m.commandId()))));
    }

    public record DeliveryNotification(String robotId, String commandId, String state, String jobId) {
    }

    private HeartbeatResponse toResponse(RobotCommand c, String ackCommandId) {
        Object parameters = c.getParameters() == null ? Map.of() : objectMapper.readTree(c.getParameters());
        return HeartbeatResponse.command(
                CommandIds.format(c.getId()),
                c.getCommandType().wire(),
                c.getEventId(),
                c.getExpiresAt().toInstant(ZoneOffset.UTC),
                parameters,
                ackCommandId);
    }
}
