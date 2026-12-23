package com.homecare.homecare.event;

import java.time.Clock;
import java.time.LocalDateTime;
import java.util.Optional;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import org.springframework.context.ApplicationEventPublisher;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.homecare.homecare.common.auth.AuthenticatedDevice;
import com.homecare.homecare.common.auth.TokenHasher;
import com.homecare.homecare.common.error.ApiException;
import com.homecare.homecare.common.time.Times;
import com.homecare.homecare.event.dto.EventAck;
import com.homecare.homecare.event.dto.EventMessageView;
import com.homecare.homecare.event.dto.IncidentView;
import com.homecare.homecare.event.dto.RobotEventRequest;
import com.homecare.homecare.notify.NotificationEvent;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import tools.jackson.databind.ObjectMapper;

@Slf4j
@Service
@RequiredArgsConstructor
public class EventService {

    private static final String STARTED = "emergency_started";
    private static final java.util.Set<String> EVIDENCE_OPTIONAL_SOURCES =
            java.util.Set.of("mmwave", "simulation", "activity_alarm");

    private final IncidentRepository incidentRepository;
    private final EventMessageRepository messageRepository;
    private final ApplicationEventPublisher publisher;
    private final ObjectMapper objectMapper;
    private final Clock clock;

    /**
     * 1) 형식·type 별 필수 필드 검사 (400)
     * 2) 같은 message_id 가 이미 있으면 내용 비교: 같으면 같은 200, 다르면 409
     * 3) emergency_started 면 사고 생성, 그 외에는 사고가 있어야 함(없으면 422, 로봇이 재시도)
     * 4) 원문 저장 후 커밋되면 관제에 알림
     */
    @Transactional
    public EventAck receive(AuthenticatedDevice device, RobotEventRequest req) {
        if (!device.deviceId().equals(req.robotId())) {
            throw ApiException.forbidden("ROBOT_ID_MISMATCH", "토큰의 로봇과 robot_id 가 다릅니다.");
        }
        int messageSeq = parseMessageSeq(req);
        validateByType(req);

        String payload = objectMapper.writeValueAsString(req);
        String payloadHash = TokenHasher.sha256Hex(payload);
        EventAck ack = new EventAck(req.messageId(), req.eventId());

        Optional<EventMessage> existing = messageRepository.findByRobotIdAndMessageId(req.robotId(), req.messageId());
        if (existing.isPresent()) {
            if (existing.get().getPayloadHash().equals(payloadHash)) {
                log.debug("중복 이벤트 {} — 같은 응답", req.messageId());
                return ack;
            }
            throw ApiException.conflict("MESSAGE_CONFLICT", "같은 message_id 에 다른 내용입니다: " + req.messageId());
        }

        LocalDateTime now = LocalDateTime.now(clock);
        Incident incident = incidentRepository.findForUpdate(req.robotId(), req.eventId()).orElse(null);
        boolean created = false;
        boolean updated = false;

        if (incident == null) {
            if (!STARTED.equals(req.type())) {
                throw ApiException.unprocessable("INCIDENT_NOT_FOUND",
                        "emergency_started 가 먼저 필요합니다: " + req.eventId());
            }
            incident = incidentRepository.save(Incident.open(req.robotId(), req, now));
            created = true;
            log.warn("사고 발생 event={} robot={} source={} severity={}", req.eventId(), req.robotId(),
                    req.source(), req.severity());
        } else if ("assessment_updated".equals(req.type())) {
            updated = incident.applyAssessment(req.severity(), req.abnormalType(), now);
        } else if ("emergency_ended".equals(req.type())) {
            updated = incident.markRobotEnded(Times.toUtc(req.ts()), now);
        }
        // 영상은 바닥의 사람을 확인한 뒤에야 켜지므로 stream_id 는 어느 이벤트에서든 처음 올 수 있다(12/15 인계)
        if (!created && incident.applyStreamId(req.detail(), now)) {
            updated = true;
            log.info("영상 시작 event={} stream={}", req.eventId(), incident.getStreamId());
        }

        EventMessage message = messageRepository.save(EventMessage.of(
                req.robotId(), req.messageId(), req.eventId(), messageSeq, req.type(), Times.toUtc(req.ts()),
                payload, payloadHash, incident.getId(), now));

        if (created) {
            publisher.publishEvent(new NotificationEvent("incident_created", IncidentView.from(incident)));
        } else if (updated) {
            publisher.publishEvent(new NotificationEvent("incident_updated", IncidentView.from(incident)));
        }
        publisher.publishEvent(new NotificationEvent("event_added", EventMessageView.from(message)));
        return ack;
    }

    /** message_id = {event_id}-{nn}. nn(01부터)을 순번으로 쓴다. */
    private static int parseMessageSeq(RobotEventRequest req) {
        Matcher m = Pattern.compile(Pattern.quote(req.eventId()) + "-(\\d{2,})").matcher(req.messageId());
        if (!m.matches()) {
            throw badRequest("INVALID_MESSAGE_ID", "message_id 는 {event_id}-{nn} 형식이어야 합니다: " + req.messageId());
        }
        int seq = Integer.parseInt(m.group(1));
        if (seq < 1) {
            throw badRequest("INVALID_MESSAGE_ID", "순번은 01부터입니다: " + req.messageId());
        }
        return seq;
    }

    private static void validateByType(RobotEventRequest req) {
        if (STARTED.equals(req.type())) {
            require(req.source(), "source");
            require(req.severity(), "severity");
            require(req.abnormalType(), "abnormal_type");
            // 좌표·알림만으로 출동하는 경우는 아직 사람을 보지 않았으므로 evidence 가 없다
            boolean evidenceOptional = EVIDENCE_OPTIONAL_SOURCES.contains(req.source());
            if (!evidenceOptional && req.evidence() == null) {
                throw badRequest("VALIDATION_FAILED",
                        "emergency_started 에는 evidence 가 필요합니다(mmwave/simulation/activity_alarm 제외).");
            }
        }
        if ("assessment_updated".equals(req.type()) && req.evidence() == null) {
            throw badRequest("VALIDATION_FAILED", "assessment_updated 에는 evidence 가 필요합니다.");
        }
    }

    private static void require(String value, String field) {
        if (value == null) {
            throw badRequest("VALIDATION_FAILED", "emergency_started 에는 " + field + " 가 필요합니다.");
        }
    }

    private static ApiException badRequest(String code, String message) {
        return new ApiException(HttpStatus.BAD_REQUEST, code, message);
    }
}
