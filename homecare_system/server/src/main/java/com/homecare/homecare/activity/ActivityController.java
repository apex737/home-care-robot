package com.homecare.homecare.activity;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.homecare.homecare.activity.ActivityService.ActivitySummary;

import lombok.RequiredArgsConstructor;

@RestController
@RequiredArgsConstructor
public class ActivityController {

    private final ActivityService activityService;

    /**
     * 활동 관찰 그래프: 방별 발견 횟수, 자세 분포.
     * GET /api/web/activity?hours=24&robot_id=tb3-01 (robot_id 생략 시 전체)
     */
    @GetMapping("/api/web/activity")
    public ActivitySummary activity(@RequestParam(name = "robot_id", required = false) String robotId,
                                    @RequestParam(name = "hours", defaultValue = "24") int hours) {
        int clamped = Math.max(1, Math.min(hours, 24 * 7));
        return activityService.summarize(robotId, clamped);
    }
}
