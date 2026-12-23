package com.homecare.homecare.common.auth;

import org.springframework.boot.web.servlet.FilterRegistrationBean;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import com.homecare.homecare.common.device.DeviceRepository;

@Configuration
public class AuthConfig {

    /** 장비 API 에만 토큰 필터를 건다. 관제 화면(/api/web/**)은 같은 LAN 전제로 인증 없음. */
    @Bean
    public FilterRegistrationBean<DeviceTokenFilter> deviceTokenFilter(DeviceRepository deviceRepository) {
        FilterRegistrationBean<DeviceTokenFilter> bean = new FilterRegistrationBean<>(new DeviceTokenFilter(deviceRepository));
        bean.addUrlPatterns("/api/robot/*", "/api/medication/*");
        bean.setOrder(1);
        return bean;
    }
}
