package com.homecare.homecare.medication.dto;

import java.time.Instant;
import java.util.List;

import com.fasterxml.jackson.annotation.JsonRawValue;
import com.homecare.homecare.common.time.Times;
import com.homecare.homecare.medication.JobIds;
import com.homecare.homecare.medication.MedicationJob;
import com.homecare.homecare.medication.MedicationJobEvent;

/** 관제 화면용 약품 작업 (목록, SSE medication_job) */
public record MedicationJobView(
        Long id,
        String jobId,
        String deviceId,
        Long scheduleId,
        String runKey,
        String medicationId,
        int quantity,
        String storageSlot,
        String destination,
        String status,
        String lastStep,
        String error,
        Instant scheduledAt,
        Instant dispatchedAt,
        Instant startedAt,
        Instant finishedAt,
        boolean abortRequested,
        List<EventView> events) {

    public record EventView(int eventSeq, String step, String status, String error, @JsonRawValue String detail,
                            Instant robotTs, Instant receivedAt) {

        public static EventView from(MedicationJobEvent e) {
            return new EventView(e.getEventSeq(), e.getStep(), e.getStatus(), e.getError(), e.getDetail(),
                    Times.toInstant(e.getRobotTs()), Times.toInstant(e.getReceivedAt()));
        }
    }

    public static MedicationJobView from(MedicationJob j, List<MedicationJobEvent> events, boolean abortRequested) {
        return new MedicationJobView(
                j.getId(), JobIds.format(j.getId()), j.getDeviceId(), j.getScheduleId(), j.getRunKey(),
                j.getMedicationId(), j.getQuantity(), j.getStorageSlot(), j.getDestination(),
                j.getStatus().name().toLowerCase(), j.getLastStep(), j.getError(),
                Times.toInstant(j.getScheduledAt()), Times.toInstant(j.getDispatchedAt()),
                Times.toInstant(j.getStartedAt()), Times.toInstant(j.getFinishedAt()), abortRequested,
                events.stream().map(EventView::from).toList());
    }
}
