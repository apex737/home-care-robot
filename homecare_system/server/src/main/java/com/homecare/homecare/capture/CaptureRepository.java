package com.homecare.homecare.capture;

import java.util.List;
import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;

public interface CaptureRepository extends JpaRepository<Capture, Long> {

    Optional<Capture> findByRobotIdAndCaptureId(String robotId, String captureId);

    List<Capture> findByIncidentIdOrderByCaptureSeqAscIdAsc(Long incidentId);
}
