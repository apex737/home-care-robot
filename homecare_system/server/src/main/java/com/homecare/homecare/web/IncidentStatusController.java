package com.homecare.homecare.web;

import java.util.Arrays;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.homecare.homecare.common.error.ApiException;
import com.homecare.homecare.event.IncidentService;
import com.homecare.homecare.event.IncidentStatus;
import com.homecare.homecare.event.dto.IncidentView;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import lombok.RequiredArgsConstructor;

/**
 * 담당자 대응 상태 변경.
 * PATCH /api/web/incidents/1/status {"status": "acknowledged" | "responding" | "resolved" | "unacknowledged"}
 */
@RestController
@RequestMapping("/api/web/incidents")
@RequiredArgsConstructor
public class IncidentStatusController {

    private final IncidentService incidentService;

    public record ChangeStatusRequest(@NotBlank String status) {
    }

    @PatchMapping("/{id}/status")
    public IncidentView changeStatus(@PathVariable Long id, @Valid @RequestBody ChangeStatusRequest req) {
        IncidentStatus next = Arrays.stream(IncidentStatus.values())
                .filter(s -> s.name().equalsIgnoreCase(req.status()))
                .findFirst()
                .orElseThrow(() -> new ApiException(HttpStatus.BAD_REQUEST, "INVALID_STATUS",
                        "status 는 unacknowledged/acknowledged/responding/resolved 중 하나입니다: " + req.status()));
        return incidentService.changeStatus(id, next);
    }
}
