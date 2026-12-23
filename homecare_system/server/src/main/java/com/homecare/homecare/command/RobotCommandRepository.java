package com.homecare.homecare.command;

import java.time.LocalDateTime;
import java.util.Collection;
import java.util.List;
import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.transaction.annotation.Transactional;

import jakarta.persistence.LockModeType;

public interface RobotCommandRepository extends JpaRepository<RobotCommand, Long> {

    /** 만료 스케줄러와 겹치지 않도록 행 잠금으로 읽는다. 오래된 순. */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("""
            select c from RobotCommand c
            where c.robotId = :robotId and c.status in :statuses and c.expiresAt > :now
            order by c.id
            """)
    List<RobotCommand> findDeliverableForUpdate(@Param("robotId") String robotId,
                                                @Param("statuses") Collection<CommandStatus> statuses,
                                                @Param("now") LocalDateTime now);

    /** 아직 결과가 오지 않은 특정 종류의 명령이 있는가 (예: 복약 배달 명령이 나가 있는 동안 약품 적재 금지) */
    boolean existsByRobotIdAndCommandTypeAndStatusIn(String robotId, CommandType commandType,
                                                     Collection<CommandStatus> statuses);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select c from RobotCommand c where c.id = :id and c.robotId = :robotId")
    Optional<RobotCommand> findForUpdate(@Param("id") Long id, @Param("robotId") String robotId);

    @Transactional
    @Modifying(clearAutomatically = true)
    @Query("""
            update RobotCommand c
            set c.status = com.homecare.homecare.command.CommandStatus.EXPIRED, c.finishedAt = :now
            where c.status in :statuses and c.expiresAt <= :now
            """)
    int expireOverdue(@Param("statuses") Collection<CommandStatus> statuses, @Param("now") LocalDateTime now);
}
