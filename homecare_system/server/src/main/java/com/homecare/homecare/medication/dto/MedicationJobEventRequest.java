package com.homecare.homecare.medication.dto;

import java.time.OffsetDateTime;
import java.util.Map;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.PositiveOrZero;
import jakarta.validation.constraints.Size;

/**
 * POST /api/medication/job-events (12/22 명세). 제어기는 200 을 받을 때까지 다음 물리 동작으로 넘어가지 않는다.
 * <pre>
 * {
 *   "job_id": "med-job-001", "event_seq": 3, "item_index": 0, "unit_index": 0,
 *   "step": "conveying",          // picking | conveying | arrived | placing | done
 *   "device": "conveyor",         // soarm | conveyor | camera | dobot (done 은 null)
 *   "status": "started",          // started | completed | failed | aborted
 *   "detail": {},
 *   "error": null,                // 실패·중단 때 {"code": "conveyor_timeout", "message": "..."}
 *   "ts": "2026-12-22T11:40:31.512+09:00"
 * }
 * </pre>
 * 첫 이벤트가 작업 수신 확인이다. 같은 (job_id, event_seq) 재전송은 내용이 같으면 200, 다르면 409.
 */
public record MedicationJobEventRequest(
        @NotBlank @Size(max = 50) String jobId,
        @NotNull @Positive Integer eventSeq,
        @PositiveOrZero Integer itemIndex,
        @PositiveOrZero Integer unitIndex,
        @NotNull @Pattern(regexp = "picking|conveying|arrived|placing|done") String step,
        @Pattern(regexp = "soarm|conveyor|camera|dobot") String device,
        @NotNull @Pattern(regexp = "started|completed|failed|aborted") String status,
        Map<String, Object> detail,
        @Valid ErrorInfo error,
        OffsetDateTime ts) {

    public record ErrorInfo(@Size(max = 100) String code, String message) {
    }

    /** 오류 코드. 실패·중단인데 코드가 없으면 null */
    public String errorCode() {
        return error == null ? null : error.code();
    }
}
