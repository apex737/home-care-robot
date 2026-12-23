package com.homecare.homecare.medication;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import jakarta.persistence.LockModeType;

public interface MedicationJobRepository extends JpaRepository<MedicationJob, Long> {

    boolean existsByRunKey(String runKey);

    boolean existsByDeviceIdAndStatus(String deviceId, MedicationJobStatus status);

    /** 아직 시작 안 된 작업 중 가장 오래된 것 (heartbeat 응답에 싣는다) */
    Optional<MedicationJob> findFirstByDeviceIdAndStatusOrderByScheduledAtAscIdAsc(String deviceId,
                                                                                  MedicationJobStatus status);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select j from MedicationJob j where j.id = :id")
    Optional<MedicationJob> findForUpdate(@Param("id") Long id);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select j from MedicationJob j where j.status = :status and j.scheduledAt < :before")
    List<MedicationJob> findStaleForUpdate(@Param("status") MedicationJobStatus status,
                                           @Param("before") LocalDateTime before);

    List<MedicationJob> findTop20ByOrderByIdDesc();
}
