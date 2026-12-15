package com.homecare.homecare.medication;

import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestAttribute;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.homecare.homecare.common.auth.AuthenticatedDevice;
import com.homecare.homecare.medication.MedicationService.JobEventAck;
import com.homecare.homecare.medication.dto.MedicationHeartbeatRequest;
import com.homecare.homecare.medication.dto.MedicationHeartbeatResponse;
import com.homecare.homecare.medication.dto.MedicationJobEventRequest;

import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;

/** 약품 작업 제어기 → 서버 (Bearer 토큰, MEDICATION 장비만) */
@RestController
@RequestMapping("/api/medication")
@RequiredArgsConstructor
public class MedicationDeviceController {

    private final MedicationService medicationService;

    @PostMapping("/heartbeat")
    public MedicationHeartbeatResponse heartbeat(@RequestAttribute(AuthenticatedDevice.ATTR) AuthenticatedDevice device,
                                                 @Valid @RequestBody MedicationHeartbeatRequest request) {
        return medicationService.heartbeat(device, request);
    }

    @PostMapping("/job-events")
    public JobEventAck jobEvents(@RequestAttribute(AuthenticatedDevice.ATTR) AuthenticatedDevice device,
                                 @Valid @RequestBody MedicationJobEventRequest request) {
        try {
            return medicationService.receiveEvent(device, request);
        } catch (DataIntegrityViolationException e) {
            // 같은 보고가 동시에 두 번 들어온 경우: 이미 저장된 쪽과 비교해 200/409
            return medicationService.receiveEvent(device, request);
        }
    }
}
