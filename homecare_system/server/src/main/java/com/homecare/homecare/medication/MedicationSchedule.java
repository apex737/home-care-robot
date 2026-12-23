package com.homecare.homecare.medication;

import java.time.DayOfWeek;
import java.time.LocalTime;
import java.util.Arrays;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/** 복약 일정. dose_time 은 한국 시각(KST). */
@Entity
@Table(name = "medication_schedules")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class MedicationSchedule {

    @Id
    private Long id;

    @Column(name = "device_id", nullable = false, length = 50)
    private String deviceId;

    @Column(name = "medication_id", nullable = false, length = 50)
    private String medicationId;

    @Column(name = "medication_name", nullable = false, length = 100)
    private String medicationName;

    @Column(name = "quantity", nullable = false)
    private int quantity;

    @Column(name = "storage_slot", nullable = false, length = 20)
    private String storageSlot;

    @Column(name = "destination", nullable = false, length = 50)
    private String destination;

    @Column(name = "dose_time", nullable = false)
    private LocalTime doseTime;

    /** MON,TUE,... / null 이면 매일 */
    @Column(name = "days_of_week", length = 27)
    private String daysOfWeek;

    @Column(name = "enabled", nullable = false)
    private boolean enabled;

    /** 관제에서 복약 시각·사용 여부 변경. 시각이 바뀌면 실행 키도 달라져 같은 날 새 작업이 생길 수 있다. */
    public void update(LocalTime newDoseTime, Boolean newEnabled) {
        if (newDoseTime != null) {
            doseTime = newDoseTime;
        }
        if (newEnabled != null) {
            enabled = newEnabled;
        }
    }

    public boolean runsOn(DayOfWeek day) {
        if (daysOfWeek == null || daysOfWeek.isBlank()) {
            return true;
        }
        String code = day.name().substring(0, 3);
        return Arrays.stream(daysOfWeek.split(",")).map(String::trim).anyMatch(code::equalsIgnoreCase);
    }
}
