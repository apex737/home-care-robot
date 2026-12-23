package com.homecare.homecare.event;

import java.util.List;
import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import jakarta.persistence.LockModeType;

public interface IncidentRepository extends JpaRepository<Incident, Long> {

    Optional<Incident> findByRobotIdAndEventId(String robotId, String eventId);

    /** 같은 사고의 이벤트가 동시에 들어와도 상태 변경이 꼬이지 않게 행 잠금 */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select i from Incident i where i.robotId = :robotId and i.eventId = :eventId")
    Optional<Incident> findForUpdate(@Param("robotId") String robotId, @Param("eventId") String eventId);

    List<Incident> findTop50ByOrderByIdDesc();
}
