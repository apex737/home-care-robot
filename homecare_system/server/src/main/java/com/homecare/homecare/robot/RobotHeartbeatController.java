package com.homecare.homecare.robot;

import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestAttribute;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.homecare.homecare.common.auth.AuthenticatedDevice;
import com.homecare.homecare.robot.dto.HeartbeatRequest;
import com.homecare.homecare.robot.dto.HeartbeatResponse;

import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;

@RestController
@RequestMapping("/api/robot")
@RequiredArgsConstructor
public class RobotHeartbeatController {

    private final RobotHeartbeatService heartbeatService;

    @PostMapping("/heartbeat")
    public HeartbeatResponse heartbeat(@RequestAttribute(AuthenticatedDevice.ATTR) AuthenticatedDevice device,
                                       @Valid @RequestBody HeartbeatRequest request) {
        return heartbeatService.handle(device, request);
    }
}
