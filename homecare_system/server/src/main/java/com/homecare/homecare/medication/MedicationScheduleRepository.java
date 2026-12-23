package com.homecare.homecare.medication;

import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

public interface MedicationScheduleRepository extends JpaRepository<MedicationSchedule, Long> {

    List<MedicationSchedule> findByEnabledTrue();

    List<MedicationSchedule> findAllByOrderByDoseTimeAsc();
}
