package com.homecare.homecare.event;

import java.util.List;
import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;

public interface EventMessageRepository extends JpaRepository<EventMessage, Long> {

    Optional<EventMessage> findByRobotIdAndMessageId(String robotId, String messageId);

    List<EventMessage> findByIncidentIdOrderByMessageSeqAscIdAsc(Long incidentId);
}
