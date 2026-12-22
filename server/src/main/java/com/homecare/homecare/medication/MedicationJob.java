package com.homecare.homecare.medication;

import java.time.LocalDateTime;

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

/**
 * 약품 준비 작업 1건. 외부 job_id = "med-job-001".
 * SCHEDULED → (제어기가 첫 job-event 를 보내면) PREPARING → PREPARED / FAILED.
 * 물리 동작 실패는 자동 재실행하지 않는다. 다시 하려면 담당자가 새 작업을 만든다.
 */
@Entity
@Table(name = "medication_jobs")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class MedicationJob {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "device_id", nullable = false, length = 50)
    private String deviceId;

    @Column(name = "schedule_id")
    private Long scheduleId;

    @Column(name = "run_key", nullable = false, length = 100)
    private String runKey;

    @Column(name = "medication_id", nullable = false, length = 50)
    private String medicationId;

    @Column(name = "quantity", nullable = false)
    private int quantity;

    @Column(name = "storage_slot", nullable = false, length = 20)
    private String storageSlot;

    @Column(name = "destination", nullable = false, length = 50)
    private String destination;

    @Column(name = "scheduled_at", nullable = false)
    private LocalDateTime scheduledAt;

    @Enumerated(EnumType.STRING)
    @Column(name = "status", nullable = false, columnDefinition = "varchar(20)")
    private MedicationJobStatus status;

    @Column(name = "last_step", length = 20)
    private String lastStep;

    @Column(name = "error", length = 255)
    private String error;

    @Column(name = "created_at", nullable = false)
    private LocalDateTime createdAt;

    @Column(name = "dispatched_at")
    private LocalDateTime dispatchedAt;

    @Column(name = "started_at")
    private LocalDateTime startedAt;

    @Column(name = "finished_at")
    private LocalDateTime finishedAt;

    public static MedicationJob fromSchedule(MedicationSchedule s, String runKey, LocalDateTime scheduledAt,
                                             LocalDateTime now) {
        return create(s.getDeviceId(), s.getId(), runKey, s.getMedicationId(), s.getQuantity(), s.getStorageSlot(),
                s.getDestination(), scheduledAt, now);
    }

    public static MedicationJob create(String deviceId, Long scheduleId, String runKey, String medicationId,
                                       int quantity, String storageSlot, String destination,
                                       LocalDateTime scheduledAt, LocalDateTime now) {
        MedicationJob j = new MedicationJob();
        j.deviceId = deviceId;
        j.scheduleId = scheduleId;
        j.runKey = runKey;
        j.medicationId = medicationId;
        j.quantity = quantity;
        j.storageSlot = storageSlot;
        j.destination = destination;
        j.scheduledAt = scheduledAt;
        j.status = MedicationJobStatus.SCHEDULED;
        j.createdAt = now;
        return j;
    }

    /** heartbeat 응답에 처음 실은 시각만 기록(이후에도 시작 보고 전까지 계속 싣는다) */
    public void markDispatched(LocalDateTime now) {
        if (dispatchedAt == null) {
            dispatchedAt = now;
        }
    }

    /**
     * job-event 반영(12/22 명세). 첫 이벤트가 곧 수신 확인이다(SCHEDULED → PREPARING).
     * failed / aborted 는 그 이벤트 하나로 작업이 끝난다(FAILED, error = 오류 코드). done/completed 면 PREPARED.
     * 끝난 작업은 바꾸지 않는다. @return 상태나 단계가 바뀌었으면 true
     */
    public boolean applyEvent(String step, String eventStatus, String errorCode, LocalDateTime now) {
        if (status.isFinished()) {
            return false;
        }
        MedicationJobStatus before = status;
        String stepBefore = lastStep;
        if (status == MedicationJobStatus.SCHEDULED) {
            status = MedicationJobStatus.PREPARING;
            startedAt = now;
        }
        lastStep = step;
        if ("failed".equals(eventStatus) || "aborted".equals(eventStatus)) {
            status = MedicationJobStatus.FAILED;
            if (errorCode != null && !errorCode.isBlank()) {
                error = errorCode;
            } else {
                error = "aborted".equals(eventStatus) ? "aborted" : step + "_failed";
            }
            finishedAt = now;
        } else if ("done".equals(step) && "completed".equals(eventStatus)) {
            status = MedicationJobStatus.PREPARED;
            finishedAt = now;
        }
        return before != status || !step.equals(stepBefore);
    }

    /** 제어기가 시작하지 않은 채 시간이 지나면 실패로 닫는다(자동 재실행 없음). */
    public void expire(LocalDateTime now) {
        status = MedicationJobStatus.FAILED;
        error = "not_started";
        finishedAt = now;
    }

    /** 제어기가 시작하기 전에 담당자가 중단한 작업 */
    public void abortBeforeStart(LocalDateTime now) {
        status = MedicationJobStatus.FAILED;
        error = "aborted";
        finishedAt = now;
    }
}
