package com.homecare.homecare.medication;

import java.time.LocalTime;
import java.time.format.DateTimeParseException;
import java.util.List;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.homecare.homecare.common.error.ApiException;
import com.homecare.homecare.medication.dto.MedicationDeviceView;
import com.homecare.homecare.medication.dto.MedicationJobView;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;
import lombok.RequiredArgsConstructor;

/** 관제 화면용 약품 API (같은 LAN 전제, 인증 없음) */
@RestController
@RequestMapping("/api/web/medication")
@RequiredArgsConstructor
public class MedicationWebController {

    private final MedicationService medicationService;
    private final MedicationScheduleRepository scheduleRepository;
    private final MedicationDeviceRegistry registry;

    public record ScheduleView(Long id, String deviceId, String medicationId, String medicationName, int quantity,
                               String storageSlot, String destination, String doseTime, String daysOfWeek,
                               boolean enabled) {

        static ScheduleView from(MedicationSchedule s) {
            return new ScheduleView(s.getId(), s.getDeviceId(), s.getMedicationId(), s.getMedicationName(),
                    s.getQuantity(), s.getStorageSlot(), s.getDestination(),
                    s.getDoseTime().toString().substring(0, 5), s.getDaysOfWeek(), s.isEnabled());
        }
    }

    public record Overview(List<MedicationDeviceView> devices, List<ScheduleView> schedules,
                           List<MedicationJobView> jobs) {
    }

    public record ManualJobRequest(@NotNull Long scheduleId) {
    }

    /** dose_time 은 "HH:mm" (KST) */
    public record UpdateScheduleRequest(String doseTime, Boolean enabled) {
    }

    /** 제어기 상태 + 일정 + 최근 작업 20건(진행 보고 포함) */
    @GetMapping
    public Overview overview() {
        return new Overview(
                registry.all(),
                scheduleRepository.findAllByOrderByDoseTimeAsc().stream().map(ScheduleView::from).toList(),
                medicationService.recentJobs());
    }

    /** 복약 시각·사용 여부 변경. PATCH /api/web/medication/schedules/2 {"dose_time": "18:30", "enabled": true} */
    @PatchMapping("/schedules/{id}")
    public ScheduleView updateSchedule(@PathVariable Long id, @RequestBody UpdateScheduleRequest req) {
        LocalTime time = null;
        if (req.doseTime() != null) {
            try {
                time = LocalTime.parse(req.doseTime());
            } catch (DateTimeParseException e) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_TIME", "dose_time 은 HH:mm 형식입니다: " + req.doseTime());
            }
        }
        return ScheduleView.from(medicationService.updateSchedule(id, time, req.enabled()));
    }

    /** 데모용 "지금 실행": 일정 내용으로 작업을 바로 만든다. POST /api/web/medication/jobs {"schedule_id": 1} */
    @PostMapping("/jobs")
    @ResponseStatus(HttpStatus.CREATED)
    public MedicationJobView createJob(@Valid @RequestBody ManualJobRequest req) {
        return medicationService.createManualJob(req.scheduleId());
    }

    /**
     * 작업 중단: POST /api/web/medication/jobs/{id}/abort (id 는 숫자, med-job-003 이면 3).
     * 제어기에 전달 전이면 바로 닫고, 전달 후면 heartbeat 의 abort_job_id 로 알린다. 끝난 작업은 409.
     */
    @PostMapping("/jobs/{id}/abort")
    public MedicationJobView abortJob(@PathVariable Long id) {
        return medicationService.requestAbort(id);
    }
}
