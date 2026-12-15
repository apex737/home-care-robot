package com.homecare.homecare.medication.dto;

import java.time.Instant;
import java.util.Map;

/** 관제 화면용 약품 제어기 상태 (GET /api/web/medication, SSE medication_status) */
public record MedicationDeviceView(
        String deviceId,
        String connectionState,
        String state,
        String currentJobId,
        String adapter,
        Map<String, String> devices,
        Instant receivedAt) {
}
