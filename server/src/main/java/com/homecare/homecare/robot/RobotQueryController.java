package com.homecare.homecare.robot;

import java.util.List;

import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import com.homecare.homecare.robot.dto.RobotStatusView;

import lombok.RequiredArgsConstructor;
import tools.jackson.databind.ObjectMapper;

@RestController
@RequiredArgsConstructor
public class RobotQueryController {

    private final RobotLatestStatusRepository statusRepository;
    private final ObjectMapper objectMapper;

    /** 로봇별 최신 상태. 화면을 처음 열 때 한 번 읽고, 이후 변화는 SSE robot_status / robot_connection 으로 받는다. */
    @GetMapping("/api/web/robots")
    @Transactional(readOnly = true)
    public List<RobotStatusView> robots() {
        return statusRepository.findAll().stream().map(s -> RobotStatusView.from(s, objectMapper)).toList();
    }
}
