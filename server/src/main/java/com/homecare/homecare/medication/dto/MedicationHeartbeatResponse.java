package com.homecare.homecare.medication.dto;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import com.fasterxml.jackson.annotation.JsonValue;
import com.homecare.homecare.common.time.Times;
import com.homecare.homecare.medication.JobIds;
import com.homecare.homecare.medication.MedicationJob;

/**
 * 약품 heartbeat 응답. 로봇 heartbeat 와 같은 모양.
 * <pre>
 * 작업 없음  {"command": "none"}
 * 작업 있음  {"job_id": "med-job-001", "command": "prepare_medication", "scheduled_at": "...",
 *            "items": [{"medication_id": "MED_A", "quantity": 1, "storage_slot": "A1"}],
 *            "destination": "evening_tray"}
 * </pre>
 * 제어기가 첫 job-event 를 보낼 때까지 같은 작업을 계속 싣는다. 제어기는 job_id 로 중복 실행을 막는다.
 */
public final class MedicationHeartbeatResponse {

    private final Map<String, Object> body = new LinkedHashMap<>();

    private MedicationHeartbeatResponse() {
    }

    public static MedicationHeartbeatResponse none() {
        MedicationHeartbeatResponse r = new MedicationHeartbeatResponse();
        r.body.put("command", "none");
        return r;
    }

    public static MedicationHeartbeatResponse job(MedicationJob j) {
        MedicationHeartbeatResponse r = new MedicationHeartbeatResponse();
        r.body.put("job_id", JobIds.format(j.getId()));
        r.body.put("command", "prepare_medication");
        r.body.put("scheduled_at", Times.toInstant(j.getScheduledAt()));
        Map<String, Object> item = new LinkedHashMap<>();
        item.put("medication_id", j.getMedicationId());
        item.put("quantity", j.getQuantity());
        item.put("storage_slot", j.getStorageSlot());
        r.body.put("items", List.of(item));
        r.body.put("destination", j.getDestination());
        return r;
    }

    @JsonValue
    public Map<String, Object> body() {
        return body;
    }
}
