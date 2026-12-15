package com.homecare.homecare.event.dto;

import java.time.Instant;

import com.fasterxml.jackson.annotation.JsonRawValue;
import com.homecare.homecare.common.time.Times;
import com.homecare.homecare.event.EventMessage;

/** 타임라인 한 칸 (사고 상세, SSE event_added). 화면은 message_seq 로 정렬하고 빠진 순번은 빈 칸. */
public record EventMessageView(
        Long incidentId,
        String eventId,
        String messageId,
        int messageSeq,
        String type,
        Instant robotTs,
        Instant receivedAt,
        @JsonRawValue String payload) {

    public static EventMessageView from(EventMessage m) {
        return new EventMessageView(m.getIncidentId(), m.getEventId(), m.getMessageId(), m.getMessageSeq(),
                m.getType(), Times.toInstant(m.getRobotTs()), Times.toInstant(m.getReceivedAt()), m.getPayload());
    }
}
