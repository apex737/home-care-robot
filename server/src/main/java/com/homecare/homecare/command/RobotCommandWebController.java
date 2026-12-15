package com.homecare.homecare.command;

import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.Map;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.homecare.homecare.common.device.DeviceRepository;
import com.homecare.homecare.common.device.DeviceType;
import com.homecare.homecare.common.error.ApiException;
import com.homecare.homecare.event.IncidentRepository;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;
import lombok.RequiredArgsConstructor;
import tools.jackson.databind.ObjectMapper;

/**
 * 관제 화면(Vue)에서 로봇 명령을 만드는 API.
 * <pre>
 * POST /api/web/robots/tb3-01/commands {"command":"simulate_mmwave","parameters":{"x":2.4,"y":1.05}}
 * POST /api/web/robots/tb3-01/commands {"command":"end_emergency","event_id":"evt-20261211-0007"}
 * </pre>
 */
@RestController
@RequestMapping("/api/web/robots/{robotId}/commands")
@RequiredArgsConstructor
public class RobotCommandWebController {

    private final RobotCommandService commandService;
    private final DeviceRepository deviceRepository;
    private final IncidentRepository incidentRepository;
    private final ObjectMapper objectMapper;

    public record CreateCommandRequest(
            @NotBlank String command,
            @Size(max = 64) String eventId,
            Map<String, Object> parameters,
            @Positive Integer ttlSeconds) {
    }

    public record CommandView(String commandId, String robotId, String command, String eventId, String status,
                              Instant expiresAt) {
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public CommandView create(@PathVariable String robotId, @Valid @RequestBody CreateCommandRequest req) {
        if (!deviceRepository.existsByDeviceIdAndDeviceType(robotId, DeviceType.ROBOT)) {
            throw ApiException.notFound("ROBOT_NOT_FOUND", "로봇이 없습니다: " + robotId);
        }
        CommandType type = CommandType.fromWire(req.command()).orElseThrow(() ->
                new ApiException(HttpStatus.BAD_REQUEST, "UNKNOWN_COMMAND", "알 수 없는 명령: " + req.command()));
        if (type == CommandType.END_EMERGENCY && req.eventId() == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "EVENT_ID_REQUIRED", "end_emergency 에는 event_id 가 필요합니다.");
        }
        Long incidentId = null;
        if (req.eventId() != null) {
            incidentId = incidentRepository.findByRobotIdAndEventId(robotId, req.eventId())
                    .orElseThrow(() -> ApiException.notFound("INCIDENT_NOT_FOUND", "사고가 없습니다: " + req.eventId()))
                    .getId();
        }

        String params = req.parameters() == null ? null : objectMapper.writeValueAsString(req.parameters());
        Duration ttl = req.ttlSeconds() == null ? null : Duration.ofSeconds(req.ttlSeconds());

        RobotCommand c = commandService.create(robotId, type, req.eventId(), incidentId, params, ttl);
        return new CommandView(CommandIds.format(c.getId()), c.getRobotId(), c.getCommandType().wire(),
                c.getEventId(), c.getStatus().name().toLowerCase(), c.getExpiresAt().toInstant(ZoneOffset.UTC));
    }
}
