package com.homecare.homecare.event;

import java.time.LocalDateTime;

import com.homecare.homecare.common.time.Times;
import com.homecare.homecare.event.dto.RobotEventRequest;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/** 사고 한 건 = event_id 하나. emergency_started 로 생긴다. */
@Entity
@Table(name = "incidents")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Incident {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "robot_id", nullable = false, length = 50)
    private String robotId;

    @Column(name = "event_id", nullable = false, length = 64)
    private String eventId;

    @Column(name = "source", nullable = false, length = 20)
    private String source;

    @Column(name = "severity", nullable = false, length = 20)
    private String severity;

    @Column(name = "abnormal_type", nullable = false, length = 30)
    private String abnormalType;

    @Enumerated(EnumType.STRING)
    @Column(name = "status", nullable = false, columnDefinition = "varchar(20)")
    private IncidentStatus status;

    @Column(name = "map_id", length = 50)
    private String mapId;

    @Column(name = "room", length = 50)
    private String room;

    @Column(name = "target_x")
    private Double targetX;

    @Column(name = "target_y")
    private Double targetY;

    @Column(name = "stream_id", length = 100)
    private String streamId;

    @Column(name = "started_at", nullable = false)
    private LocalDateTime startedAt;

    @Column(name = "robot_ended_at")
    private LocalDateTime robotEndedAt;

    @Column(name = "resolved_at")
    private LocalDateTime resolvedAt;

    @Column(name = "created_at", nullable = false)
    private LocalDateTime createdAt;

    @Column(name = "updated_at", nullable = false)
    private LocalDateTime updatedAt;

    public static Incident open(String robotId, RobotEventRequest req, LocalDateTime now) {
        Incident i = new Incident();
        i.robotId = robotId;
        i.eventId = req.eventId();
        i.source = req.source();
        i.severity = req.severity();
        i.abnormalType = req.abnormalType();
        i.status = IncidentStatus.UNACKNOWLEDGED;
        i.mapId = req.mapId();
        i.room = req.room();
        if (req.target() != null) {
            i.targetX = req.target().x();
            i.targetY = req.target().y();
        }
        if (req.detail() != null && req.detail().get("stream_id") instanceof String s) {
            i.streamId = s;
        }
        i.startedAt = Times.toUtc(req.ts());
        i.createdAt = now;
        i.updatedAt = now;
        return i;
    }

    /** 이벤트 detail 에 stream_id 가 처음 오면 저장. 이미 있으면 바꾸지 않는다. @return 저장했으면 true */
    public boolean applyStreamId(java.util.Map<String, Object> detail, LocalDateTime now) {
        if (streamId != null || detail == null || !(detail.get("stream_id") instanceof String s) || s.isBlank()) {
            return false;
        }
        streamId = s.length() > 100 ? s.substring(0, 100) : s;
        updatedAt = now;
        return true;
    }

    /** assessment_updated: 들어온 값만 바꾼다. @return 바뀐 게 있으면 true */
    public boolean applyAssessment(String newSeverity, String newAbnormalType, LocalDateTime now) {
        boolean changed = false;
        if (newSeverity != null && !newSeverity.equals(severity)) {
            severity = newSeverity;
            changed = true;
        }
        if (newAbnormalType != null && !newAbnormalType.equals(abnormalType)) {
            abnormalType = newAbnormalType;
            changed = true;
        }
        if (changed) {
            updatedAt = now;
        }
        return changed;
    }

    /** 담당자 대응 상태 변경. resolved 로 가면 해결 시각을 남기고, 되돌리면 지운다. @return 바뀌었으면 true */
    public boolean changeStatus(IncidentStatus next, LocalDateTime now) {
        if (next == status) {
            return false;
        }
        status = next;
        resolvedAt = next == IncidentStatus.RESOLVED ? now : null;
        updatedAt = now;
        return true;
    }

    /** emergency_ended: 로봇 응급 모드 종료만 기록. 사고 해결(status)은 바꾸지 않는다. */
    public boolean markRobotEnded(LocalDateTime robotTs, LocalDateTime now) {
        if (robotEndedAt != null) {
            return false;
        }
        robotEndedAt = robotTs;
        updatedAt = now;
        return true;
    }
}
