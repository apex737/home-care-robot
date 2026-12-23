package com.homecare.homecare.event;

import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestAttribute;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.homecare.homecare.common.auth.AuthenticatedDevice;
import com.homecare.homecare.event.dto.EventAck;
import com.homecare.homecare.event.dto.RobotEventRequest;

import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;

@RestController
@RequestMapping("/api/robot")
@RequiredArgsConstructor
public class RobotEventController {

    private final EventService eventService;

    @PostMapping("/events")
    public EventAck events(@RequestAttribute(AuthenticatedDevice.ATTR) AuthenticatedDevice device,
                           @Valid @RequestBody RobotEventRequest request) {
        try {
            return eventService.receive(device, request);
        } catch (DataIntegrityViolationException e) {
            // 같은 메시지가 동시에 두 번 들어와 유일 제약에 걸린 경우: 이미 저장된 쪽과 비교해 200/409
            return eventService.receive(device, request);
        }
    }
}
