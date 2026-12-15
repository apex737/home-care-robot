package com.homecare.homecare.common.config;

import java.time.Clock;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.EnableScheduling;

@Configuration
@EnableScheduling
public class AppConfig {

    /** 서버의 모든 시각은 UTC. 테스트에서 고정 Clock 으로 바꿔 끼울 수 있게 Bean 으로 둔다. */
    @Bean
    public Clock clock() {
        return Clock.systemUTC();
    }
}
