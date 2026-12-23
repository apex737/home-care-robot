package com.homecare.homecare.command;

import java.util.Optional;

/** 외부 command_id("cmd-001") ↔ DB id(1) 변환 */
public final class CommandIds {

    private static final String PREFIX = "cmd-";

    private CommandIds() {
    }

    public static String format(long id) {
        return String.format("%s%03d", PREFIX, id);
    }

    public static Optional<Long> parse(String commandId) {
        if (commandId == null || !commandId.startsWith(PREFIX)) {
            return Optional.empty();
        }
        try {
            return Optional.of(Long.parseLong(commandId.substring(PREFIX.length())));
        } catch (NumberFormatException e) {
            return Optional.empty();
        }
    }
}
