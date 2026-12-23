package com.homecare.homecare.command;

import java.util.Arrays;
import java.util.Optional;

/** DB 에는 enum 이름(대문자), API 에는 wire 값(소문자)을 쓴다. */
public enum CommandType {
    END_EMERGENCY("end_emergency"),
    SIMULATE_MMWAVE("simulate_mmwave"),
    /** 약품 준비 완료를 로봇이 대상자에게 알림. 약품 작업이 prepared 가 되면 서버가 자동으로 만든다. */
    MEDICATION_REMINDER("medication_reminder"),
    /** 활동 미감지 출동: 좌표 없이 방을 차례로 둘러본다(12/15 인계). parameters 없음 */
    CHECK_RESIDENT("check_resident");

    private final String wire;

    CommandType(String wire) {
        this.wire = wire;
    }

    public String wire() {
        return wire;
    }

    public static Optional<CommandType> fromWire(String value) {
        return Arrays.stream(values()).filter(t -> t.wire.equals(value)).findFirst();
    }
}
