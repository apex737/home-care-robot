package com.homecare.homecare.medication;

import java.util.Optional;

/** 외부 job_id("med-job-001") ↔ DB id(1) 변환 */
public final class JobIds {

    private static final String PREFIX = "med-job-";

    private JobIds() {
    }

    public static String format(long id) {
        return String.format("%s%03d", PREFIX, id);
    }

    public static Optional<Long> parse(String jobId) {
        if (jobId == null || !jobId.startsWith(PREFIX)) {
            return Optional.empty();
        }
        try {
            return Optional.of(Long.parseLong(jobId.substring(PREFIX.length())));
        } catch (NumberFormatException e) {
            return Optional.empty();
        }
    }
}
