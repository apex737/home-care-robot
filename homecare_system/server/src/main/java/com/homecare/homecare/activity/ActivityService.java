package com.homecare.homecare.activity;

import java.time.Clock;
import java.time.Duration;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.time.format.DateTimeParseException;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import com.homecare.homecare.activity.ActivitySampleRepository.KeyCount;
import com.homecare.homecare.common.time.Times;

import lombok.RequiredArgsConstructor;

@Service
@RequiredArgsConstructor
public class ActivityService {

    /** heartbeat 는 1~2초마다 오지만 그래프에는 5초에 한 번이면 충분하다(하루 약 1.7만 행). */
    private static final Duration SAMPLE_INTERVAL = Duration.ofSeconds(5);

    private final ActivitySampleRepository repository;
    private final Clock clock;
    private final Map<String, LocalDateTime> lastSample = new ConcurrentHashMap<>();

    public record CountItem(String key, long count) {
    }

    public record ActivitySummary(
            String robotId,
            int hours,
            java.time.Instant from,
            long samples,
            long validSamples,
            long foundSamples,
            List<CountItem> rooms,
            List<CountItem> postures) {
    }

    /** heartbeat 처리 중에 호출. person 이 없거나 간격이 짧으면 건너뛴다. */
    @Transactional(propagation = Propagation.MANDATORY)
    public void record(String robotId, Map<String, Object> person, Boolean docked, LocalDateTime now) {
        // HOME 대기 중에는 카메라가 벽을 보므로 "사람 없음"이 방이 비었다는 뜻이 아니다 → 표본에서 뺀다
        if (person == null || Boolean.TRUE.equals(docked)) {
            return;
        }
        LocalDateTime last = lastSample.get(robotId);
        if (last != null && Duration.between(last, now).compareTo(SAMPLE_INTERVAL) < 0) {
            return;
        }
        lastSample.put(robotId, now);

        repository.save(ActivitySample.builder()
                .robotId(robotId)
                .observedAt(parseTime(person.get("observed_at"), now))
                .detected(person.get("detected") instanceof Boolean b ? b : null)
                .confidence(person.get("confidence") instanceof Number n ? n.doubleValue() : null)
                .room(asString(person.get("room")))
                .posture(asString(person.get("posture")))
                .activity(asString(person.get("activity")))
                .observationQuality(asString(person.get("observation_quality")))
                .build());
    }

    @Transactional(readOnly = true)
    public ActivitySummary summarize(String robotId, int hours) {
        LocalDateTime from = LocalDateTime.now(clock).minusHours(hours);
        List<KeyCount> quality = repository.countByQuality(robotId, from);
        long samples = quality.stream().mapToLong(KeyCount::getN).sum();
        long valid = quality.stream().filter(q -> "valid".equals(q.getK())).mapToLong(KeyCount::getN).sum();

        List<CountItem> rooms = toItems(repository.countFoundByRoom(robotId, from));
        List<CountItem> postures = toItems(repository.countFoundByPosture(robotId, from));
        long found = rooms.stream().mapToLong(CountItem::count).sum();

        return new ActivitySummary(robotId, hours, Times.toInstant(from), samples, valid, found, rooms, postures);
    }

    private static List<CountItem> toItems(List<KeyCount> rows) {
        return rows.stream().map(r -> new CountItem(r.getK(), r.getN())).toList();
    }

    private static LocalDateTime parseTime(Object value, LocalDateTime fallback) {
        if (value instanceof String s) {
            try {
                return Times.toUtc(OffsetDateTime.parse(s));
            } catch (DateTimeParseException ignored) {
                // 형식이 틀리면 서버 시각으로
            }
        }
        return fallback;
    }

    private static String asString(Object value) {
        return value instanceof String s && s.length() <= 50 ? s : null;
    }
}
