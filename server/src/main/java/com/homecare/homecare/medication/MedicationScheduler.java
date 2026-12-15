package com.homecare.homecare.medication;

import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;

/** 30초마다 복약 일정을 보고 작업을 만들고, 시작 안 된 작업을 정리한다. */
@Slf4j
@Component
@RequiredArgsConstructor
public class MedicationScheduler {

    private final MedicationService medicationService;

    @Scheduled(initialDelay = 5_000, fixedDelay = 30_000)
    public void tick() {
        try {
            medicationService.createDueJobs();
            medicationService.expireStaleJobs();
        } catch (Exception e) {
            log.error("약품 스케줄러 오류", e);
        }
    }
}
