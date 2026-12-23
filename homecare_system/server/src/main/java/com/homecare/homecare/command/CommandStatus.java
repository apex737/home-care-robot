package com.homecare.homecare.command;

import java.util.EnumSet;
import java.util.Set;

public enum CommandStatus {
    PENDING,
    SENT,
    COMPLETED,
    FAILED,
    EXPIRED;

    /** heartbeat 응답에 계속 실어 보내는 상태 */
    public static final Set<CommandStatus> ACTIVE = EnumSet.of(PENDING, SENT);

    /** 로봇이 결과를 보고한 상태(ack 대상) */
    public static final Set<CommandStatus> REPORTED = EnumSet.of(COMPLETED, FAILED);
}
