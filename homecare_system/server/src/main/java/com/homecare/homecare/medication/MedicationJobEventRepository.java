package com.homecare.homecare.medication;

import java.util.Collection;
import java.util.List;
import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;

public interface MedicationJobEventRepository extends JpaRepository<MedicationJobEvent, Long> {

    Optional<MedicationJobEvent> findByJobIdAndEventSeq(Long jobId, int eventSeq);

    List<MedicationJobEvent> findByJobIdOrderByEventSeqAsc(Long jobId);

    List<MedicationJobEvent> findByJobIdInOrderByJobIdAscEventSeqAsc(Collection<Long> jobIds);
}
