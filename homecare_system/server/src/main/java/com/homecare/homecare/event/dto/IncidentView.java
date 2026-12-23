package com.homecare.homecare.event.dto;

import java.time.Instant;

import com.homecare.homecare.common.time.Times;
import com.homecare.homecare.event.Incident;

/** 관제 화면용 사고 요약 (목록, SSE incident_created / incident_updated) */
public record IncidentView(
        Long id,
        String eventId,
        String robotId,
        String source,
        String severity,
        String abnormalType,
        String status,
        String mapId,
        String room,
        Double targetX,
        Double targetY,
        String streamId,
        Instant startedAt,
        Instant robotEndedAt,
        Instant resolvedAt,
        Instant updatedAt) {

    public static IncidentView from(Incident i) {
        return new IncidentView(
                i.getId(), i.getEventId(), i.getRobotId(), i.getSource(), i.getSeverity(), i.getAbnormalType(),
                i.getStatus().name().toLowerCase(), i.getMapId(), i.getRoom(), i.getTargetX(), i.getTargetY(),
                i.getStreamId(), Times.toInstant(i.getStartedAt()), Times.toInstant(i.getRobotEndedAt()),
                Times.toInstant(i.getResolvedAt()), Times.toInstant(i.getUpdatedAt()));
    }
}
