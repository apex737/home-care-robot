package com.homecare.homecare.medication;

/** 02 문서 작업 상태: scheduled / preparing / prepared / failed */
public enum MedicationJobStatus {
    SCHEDULED,
    PREPARING,
    PREPARED,
    FAILED;

    public boolean isFinished() {
        return this == PREPARED || this == FAILED;
    }
}
