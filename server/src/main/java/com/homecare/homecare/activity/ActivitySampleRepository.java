package com.homecare.homecare.activity;

import java.time.LocalDateTime;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface ActivitySampleRepository extends JpaRepository<ActivitySample, Long> {

    /** 집계 한 줄: 이름(방·자세)과 횟수 */
    interface KeyCount {
        String getK();

        Long getN();
    }

    /** 사람을 발견한 표본 수, 방별 */
    @Query("""
            select coalesce(s.room, 'unknown') as k, count(s) as n
            from ActivitySample s
            where s.observedAt >= :from and s.detected = true and (:robotId is null or s.robotId = :robotId)
            group by coalesce(s.room, 'unknown')
            order by count(s) desc
            """)
    List<KeyCount> countFoundByRoom(@Param("robotId") String robotId, @Param("from") LocalDateTime from);

    /** 사람을 발견한 표본 수, 자세별 */
    @Query("""
            select coalesce(s.posture, 'unknown') as k, count(s) as n
            from ActivitySample s
            where s.observedAt >= :from and s.detected = true and (:robotId is null or s.robotId = :robotId)
            group by coalesce(s.posture, 'unknown')
            order by count(s) desc
            """)
    List<KeyCount> countFoundByPosture(@Param("robotId") String robotId, @Param("from") LocalDateTime from);

    /** 관찰 품질별 표본 수 (valid / occluded / unavailable) */
    @Query("""
            select coalesce(s.observationQuality, 'unknown') as k, count(s) as n
            from ActivitySample s
            where s.observedAt >= :from and (:robotId is null or s.robotId = :robotId)
            group by coalesce(s.observationQuality, 'unknown')
            """)
    List<KeyCount> countByQuality(@Param("robotId") String robotId, @Param("from") LocalDateTime from);
}
