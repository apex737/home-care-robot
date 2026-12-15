package com.homecare.homecare.event;

/** 담당자 대응 상태. 로봇 응급 모드 종료(emergency_ended)와는 별개로 관리한다. */
public enum IncidentStatus {
    UNACKNOWLEDGED,
    ACKNOWLEDGED,
    RESPONDING,
    RESOLVED
}
