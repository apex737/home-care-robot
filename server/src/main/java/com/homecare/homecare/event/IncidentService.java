package com.homecare.homecare.event;

import java.time.Clock;
import java.time.LocalDateTime;

import org.springframework.context.ApplicationEventPublisher;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.homecare.homecare.common.error.ApiException;
import com.homecare.homecare.event.dto.IncidentView;
import com.homecare.homecare.notify.NotificationEvent;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;

/** 담당자 대응 상태 변경. 로봇 응급 모드와는 별개로 사람이 관리한다. */
@Slf4j
@Service
@RequiredArgsConstructor
public class IncidentService {

    private final IncidentRepository incidentRepository;
    private final ApplicationEventPublisher publisher;
    private final Clock clock;

    @Transactional
    public IncidentView changeStatus(Long id, IncidentStatus next) {
        Incident incident = incidentRepository.findById(id)
                .orElseThrow(() -> ApiException.notFound("INCIDENT_NOT_FOUND", "사고가 없습니다: " + id));
        IncidentStatus prev = incident.getStatus();
        if (incident.changeStatus(next, LocalDateTime.now(clock))) {
            log.info("사고 대응 상태 {} {} → {}", incident.getEventId(), prev, next);
            publisher.publishEvent(new NotificationEvent("incident_updated", IncidentView.from(incident)));
        }
        return IncidentView.from(incident);
    }
}
