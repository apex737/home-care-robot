package com.homecare.homecare.common.time;

import java.time.Instant;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;

/** DB 는 UTC LocalDateTime, API 는 offset 포함 시각. 둘 사이 변환. */
public final class Times {

    private Times() {
    }

    public static LocalDateTime toUtc(OffsetDateTime t) {
        return t == null ? null : LocalDateTime.ofInstant(t.toInstant(), ZoneOffset.UTC);
    }

    public static Instant toInstant(LocalDateTime utc) {
        return utc == null ? null : utc.toInstant(ZoneOffset.UTC);
    }
}
