package com.homecare.homecare.common.auth;

import com.homecare.homecare.common.device.DeviceType;

/**
 * 토큰 필터가 확인한 장비. 컨트롤러에서
 * {@code @RequestAttribute(AuthenticatedDevice.ATTR) AuthenticatedDevice device} 로 받는다.
 */
public record AuthenticatedDevice(String deviceId, DeviceType type) {

    public static final String ATTR = "homecare.authenticatedDevice";
}
