package com.homecare.homecare.command;

import java.time.Clock;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

import org.springframework.context.ApplicationEventPublisher;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import com.homecare.homecare.command.dto.CommandResultNotification;
import com.homecare.homecare.notify.NotificationEvent;
import com.homecare.homecare.robot.dto.HeartbeatRequest.CommandResult;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import tools.jackson.databind.ObjectMapper;

@Slf4j
@Service
@RequiredArgsConstructor
public class RobotCommandService {

    public static final Duration DEFAULT_TTL = Duration.ofSeconds(60);

    private final RobotCommandRepository commandRepository;
    private final ApplicationEventPublisher publisher;
    private final ObjectMapper objectMapper;
    private final Clock clock;

    @Transactional
    public RobotCommand create(String robotId, CommandType type, String eventId, Long incidentId,
                               String parametersJson, Duration ttl) {
        RobotCommand command = RobotCommand.create(robotId, type, eventId, incidentId, parametersJson,
                LocalDateTime.now(clock), ttl == null ? DEFAULT_TTL : ttl);
        RobotCommand saved = commandRepository.save(command);
        log.info("명령 생성 {} robot={} type={} event={}", CommandIds.format(saved.getId()), robotId, type, eventId);
        return saved;
    }

    /**
     * heartbeat 의 command_result 반영. 처음 받은 결과든 재보고든 그 응답에 실을
     * ack_command_id 를 돌려준다. 모르는 command_id 도 확인해 줘서 로봇이 무한 재보고하지 않게 한다.
     */
    @Transactional(propagation = Propagation.MANDATORY)
    public String applyResult(String robotId, CommandResult result, LocalDateTime now) {
        Optional<RobotCommand> command = CommandIds.parse(result.commandId())
                .flatMap(id -> commandRepository.findForUpdate(id, robotId));

        if (command.isEmpty()) {
            log.warn("모르는 명령의 결과 robot={} command_id={} — 확인만 보냄", robotId, result.commandId());
            return result.commandId();
        }

        RobotCommand c = command.get();
        if (c.applyResult(result.succeeded(), result.error(), now)) {
            log.info("명령 결과 {} robot={} status={} error={}", result.commandId(), robotId, result.status(),
                    result.error());
            publisher.publishEvent(new NotificationEvent("command_result", new CommandResultNotification(
                    result.commandId(), robotId, c.getCommandType().wire(), c.getEventId(), result.status(),
                    result.error())));
        }
        c.markAcked(now);
        return result.commandId();
    }

    /** 아직 결과가 오지 않은(PENDING·SENT) 그 종류의 명령이 있는가 */
    @Transactional(readOnly = true)
    public boolean hasOpenCommand(String robotId, CommandType type) {
        return commandRepository.existsByRobotIdAndCommandTypeAndStatusIn(robotId, type,
                java.util.List.of(CommandStatus.PENDING, CommandStatus.SENT));
    }

    /** medication_reminder 명령이 어느 약품 작업의 배달인지 (parameters.job_id). 모르면 null */
    @Transactional(readOnly = true)
    public String jobIdOfReminder(String commandId) {
        return CommandIds.parse(commandId)
                .flatMap(commandRepository::findById)
                .filter(c -> c.getCommandType() == CommandType.MEDICATION_REMINDER && c.getParameters() != null)
                .map(c -> objectMapper.readValue(c.getParameters(), java.util.Map.class).get("job_id"))
                .filter(String.class::isInstance)
                .map(String.class::cast)
                .orElse(null);
    }

    /** 결과가 오지 않은 명령 중 가장 오래된 1개를 SENT 로 표시하고 돌려준다. */
    @Transactional(propagation = Propagation.MANDATORY)
    public Optional<RobotCommand> nextForDelivery(String robotId, LocalDateTime now) {
        List<RobotCommand> deliverable =
                commandRepository.findDeliverableForUpdate(robotId, CommandStatus.ACTIVE, now);
        if (deliverable.isEmpty()) {
            return Optional.empty();
        }
        RobotCommand next = deliverable.get(0);
        next.markSent(now);
        return Optional.of(next);
    }
}
