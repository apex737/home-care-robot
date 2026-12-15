package com.homecare.homecare.medication.dto;

import java.time.OffsetDateTime;
import java.util.Map;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;

/**
 * POST /api/medication/job-events (02 문서 + 서버·약품 담당 결정).
 * <pre>
 * {
 *   "job_id": "med-job-001", "event_seq": 3, "ts": "2026-12-14T18:00:21+09:00",
 *   "step": "arrived",            // picking | conveying | arrived | placing | done
 *   "status": "succeeded",        // started | succeeded | failed
 *   "error": null,                // 실패 시 사유 (예: grip_failed, not_arrived, wrong_medication)
 *   "detail": {"detected_medication_id": "MED_A", "match": true}   // 선택. D435i 판별 결과 등
 * }
 * </pre>
 * 첫 이벤트(보통 picking started)가 작업 수신 확인이다. event_seq 는 작업 안에서 1부터.
 */
public record MedicationJobEventRequest(
        @NotBlank @Size(max = 50) String jobId,
        @NotNull @Positive Integer eventSeq,
        OffsetDateTime ts,
        @NotNull @Pattern(regexp = "picking|conveying|arrived|placing|done") String step,
        @NotNull @Pattern(regexp = "started|succeeded|failed") String status,
        @Size(max = 255) String error,
        Map<String, Object> detail) {
}
