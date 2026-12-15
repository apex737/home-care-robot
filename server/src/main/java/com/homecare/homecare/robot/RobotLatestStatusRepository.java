package com.homecare.homecare.robot;

import java.time.LocalDateTime;
import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.transaction.annotation.Transactional;

import jakarta.persistence.LockModeType;

public interface RobotLatestStatusRepository extends JpaRepository<RobotLatestStatus, String> {

    /** 같은 로봇의 heartbeat 가 동시에 들어와도 seq 비교가 꼬이지 않도록 행 잠금 */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select s from RobotLatestStatus s where s.robotId = :robotId")
    Optional<RobotLatestStatus> findForUpdate(@Param("robotId") String robotId);

    /**
     * 연결 상태 하향(ONLINE→DELAYED→OFFLINE). 조회 이후 새 heartbeat 가 들어왔으면
     * received_at 이 달라져 0건이 되므로, 방금 온 heartbeat 를 덮어쓰지 않는다.
     */
    @Transactional
    @Modifying(clearAutomatically = true)
    @Query("""
            update RobotLatestStatus s
            set s.connectionState = :next, s.stateChangedAt = :now
            where s.robotId = :robotId and s.receivedAt = :seenReceivedAt and s.connectionState <> :next
            """)
    int downgradeConnection(@Param("robotId") String robotId,
                            @Param("next") ConnectionState next,
                            @Param("now") LocalDateTime now,
                            @Param("seenReceivedAt") LocalDateTime seenReceivedAt);
}
