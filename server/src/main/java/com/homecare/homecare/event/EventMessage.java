package com.homecare.homecare.event;

import java.time.LocalDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/** 로봇이 보낸 이벤트 원문. (robot_id, message_id) 유일. 타임라인은 message_seq 순. */
@Entity
@Table(name = "event_messages")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class EventMessage {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "robot_id", nullable = false, length = 50)
    private String robotId;

    @Column(name = "message_id", nullable = false, length = 80)
    private String messageId;

    @Column(name = "event_id", nullable = false, length = 64)
    private String eventId;

    @Column(name = "message_seq", nullable = false)
    private int messageSeq;

    @Column(name = "type", nullable = false, length = 30)
    private String type;

    @Column(name = "robot_ts", nullable = false)
    private LocalDateTime robotTs;

    @Column(name = "payload", nullable = false, columnDefinition = "json")
    private String payload;

    @Column(name = "payload_hash", nullable = false, columnDefinition = "char(64)")
    private String payloadHash;

    @Column(name = "incident_id")
    private Long incidentId;

    @Column(name = "received_at", nullable = false)
    private LocalDateTime receivedAt;

    public static EventMessage of(String robotId, String messageId, String eventId, int messageSeq, String type,
                                  LocalDateTime robotTs, String payload, String payloadHash, Long incidentId,
                                  LocalDateTime now) {
        EventMessage m = new EventMessage();
        m.robotId = robotId;
        m.messageId = messageId;
        m.eventId = eventId;
        m.messageSeq = messageSeq;
        m.type = type;
        m.robotTs = robotTs;
        m.payload = payload;
        m.payloadHash = payloadHash;
        m.incidentId = incidentId;
        m.receivedAt = now;
        return m;
    }
}
