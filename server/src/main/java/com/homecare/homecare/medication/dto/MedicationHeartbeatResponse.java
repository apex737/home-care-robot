package com.homecare.homecare.medication.dto;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import com.homecare.homecare.common.time.Times;
import com.homecare.homecare.medication.JobIds;
import com.homecare.homecare.medication.MedicationJob;

/**
 * 약품 heartbeat 응답 (12/22 명세).
 * <pre>
 * {
 *   "job": {"job_id": "med-job-001", "command": "prepare_medication", "scheduled_at": "...",
 *           "destination": "robot_basket",
 *           "items": [{"medication_id": "MED_A", "quantity": 1, "storage_slot": "A1"}]},   // 없으면 null
 *   "robot_dock_ready": true,      // 터틀봇이 HOME(Dobot 적재 위치)에 있고 응급이 아니면 true
 *   "abort_job_id": null           // 중단할 job
 * }
 * </pre>
 * 제어기는 idle 이고 처음 보는 job_id 일 때만 시작한다. 서버는 첫 job-event 를 받을 때까지 같은 job 을 계속 싣는다.
 */
public record MedicationHeartbeatResponse(Map<String, Object> job, boolean robotDockReady, String abortJobId) {

    /** 약은 언제나 터틀봇 바구니로 간다(명세: destination 은 robot_basket 또는 생략) */
    public static final String DESTINATION = "robot_basket";

    public static Map<String, Object> jobBody(MedicationJob j) {
        Map<String, Object> item = new LinkedHashMap<>();
        item.put("medication_id", j.getMedicationId());
        item.put("quantity", j.getQuantity());
        item.put("storage_slot", j.getStorageSlot());
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("job_id", JobIds.format(j.getId()));
        body.put("command", "prepare_medication");
        body.put("scheduled_at", Times.toInstant(j.getScheduledAt()));
        body.put("destination", DESTINATION);
        body.put("items", List.of(item));
        return body;
    }
}
