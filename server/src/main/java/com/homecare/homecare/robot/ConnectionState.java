package com.homecare.homecare.robot;

import java.time.Duration;

public enum ConnectionState {
    ONLINE,
    DELAYED,
    OFFLINE;

    public static final Duration DELAYED_AFTER = Duration.ofSeconds(10);
    public static final Duration OFFLINE_AFTER = Duration.ofSeconds(30);

    /** 마지막 수신 후 경과 시간으로 상태 판정 */
    public static ConnectionState fromSilence(Duration sinceLastHeartbeat) {
        if (sinceLastHeartbeat.compareTo(OFFLINE_AFTER) >= 0) {
            return OFFLINE;
        }
        if (sinceLastHeartbeat.compareTo(DELAYED_AFTER) >= 0) {
            return DELAYED;
        }
        return ONLINE;
    }
}
