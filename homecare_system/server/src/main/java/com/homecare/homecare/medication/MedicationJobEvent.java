package com.homecare.homecare.medication;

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

/** 약품 작업 진행 보고 원문. (job_id, event_seq) 유일. */
@Entity
@Table(name = "medication_job_events")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class MedicationJobEvent {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "job_id", nullable = false)
    private Long jobId;

    @Column(name = "event_seq", nullable = false)
    private int eventSeq;

    @Column(name = "step", nullable = false, length = 20)
    private String step;

    @Column(name = "status", nullable = false, length = 20)
    private String status;

    @Column(name = "error", length = 255)
    private String error;

    @Column(name = "detail", columnDefinition = "json")
    private String detail;

    @Column(name = "robot_ts")
    private LocalDateTime robotTs;

    @Column(name = "payload_hash", nullable = false, columnDefinition = "char(64)")
    private String payloadHash;

    @Column(name = "received_at", nullable = false)
    private LocalDateTime receivedAt;

    @Builder
    private MedicationJobEvent(Long jobId, int eventSeq, String step, String status, String error, String detail,
                               LocalDateTime robotTs, String payloadHash, LocalDateTime receivedAt) {
        this.jobId = jobId;
        this.eventSeq = eventSeq;
        this.step = step;
        this.status = status;
        this.error = error;
        this.detail = detail;
        this.robotTs = robotTs;
        this.payloadHash = payloadHash;
        this.receivedAt = receivedAt;
    }
}
