package com.homecare.homecare.command;

import java.time.Clock;
import java.time.LocalDateTime;

import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;

@Slf4j
@Component
@RequiredArgsConstructor
public class CommandExpiryScheduler {

    private final RobotCommandRepository commandRepository;
    private final Clock clock;

    @Scheduled(fixedDelay = 5_000)
    public void expireOverdue() {
        int expired = commandRepository.expireOverdue(CommandStatus.ACTIVE, LocalDateTime.now(clock));
        if (expired > 0) {
            log.info("만료 처리된 명령 {}건", expired);
        }
    }
}
