package com.homecare.homecare.activity;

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

/**
 * heartbeat person 표본. detected: 관찰 불가 null, 유효 관찰에서 미발견 false(외출의 증거 아님), 발견 true.
 */
@Entity
@Table(name = "activity_samples")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class ActivitySample {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "robot_id", nullable = false, length = 50)
    private String robotId;

    @Column(name = "observed_at", nullable = false)
    private LocalDateTime observedAt;

    @Column(name = "detected")
    private Boolean detected;

    @Column(name = "confidence")
    private Double confidence;

    @Column(name = "room", length = 50)
    private String room;

    @Column(name = "posture", length = 20)
    private String posture;

    @Column(name = "activity", length = 20)
    private String activity;

    @Column(name = "observation_quality", length = 20)
    private String observationQuality;

    @Builder
    private ActivitySample(String robotId, LocalDateTime observedAt, Boolean detected, Double confidence, String room,
                           String posture, String activity, String observationQuality) {
        this.robotId = robotId;
        this.observedAt = observedAt;
        this.detected = detected;
        this.confidence = confidence;
        this.room = room;
        this.posture = posture;
        this.activity = activity;
        this.observationQuality = observationQuality;
    }
}
