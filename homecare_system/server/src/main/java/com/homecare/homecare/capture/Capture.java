package com.homecare.homecare.capture;

import java.time.LocalDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;

/** 사진 메타데이터. 이미지 자체는 파일 스토리지(storage_key)에 있다. */
@Entity
@Table(name = "captures")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Capture {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "robot_id", nullable = false, length = 50)
    private String robotId;

    @Column(name = "capture_id", nullable = false, length = 64)
    private String captureId;

    @Column(name = "event_id", nullable = false, length = 64)
    private String eventId;

    @Column(name = "incident_id", nullable = false)
    private Long incidentId;

    @Column(name = "capture_seq")
    private Integer captureSeq;

    @Column(name = "storage_key", nullable = false, length = 255)
    private String storageKey;

    @Column(name = "content_type", nullable = false, length = 50)
    private String contentType;

    @Column(name = "size_bytes", nullable = false)
    private int sizeBytes;

    @Column(name = "width")
    private Integer width;

    @Column(name = "height")
    private Integer height;

    @Column(name = "sha256", nullable = false, columnDefinition = "char(64)")
    private String sha256;

    @Column(name = "meta", nullable = false, columnDefinition = "json")
    private String meta;

    @Column(name = "robot_ts")
    private LocalDateTime robotTs;

    @Column(name = "received_at", nullable = false)
    private LocalDateTime receivedAt;

    @Builder
    private Capture(String robotId, String captureId, String eventId, Long incidentId, Integer captureSeq,
                    String storageKey, String contentType, int sizeBytes, Integer width, Integer height,
                    String sha256, String meta, LocalDateTime robotTs, LocalDateTime receivedAt) {
        this.robotId = robotId;
        this.captureId = captureId;
        this.eventId = eventId;
        this.incidentId = incidentId;
        this.captureSeq = captureSeq;
        this.storageKey = storageKey;
        this.contentType = contentType;
        this.sizeBytes = sizeBytes;
        this.width = width;
        this.height = height;
        this.sha256 = sha256;
        this.meta = meta;
        this.robotTs = robotTs;
        this.receivedAt = receivedAt;
    }
}
