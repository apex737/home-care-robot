package com.homecare.homecare.common.auth;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Optional;

import org.springframework.web.filter.OncePerRequestFilter;

import com.homecare.homecare.common.device.Device;
import com.homecare.homecare.common.device.DeviceRepository;
import com.homecare.homecare.common.device.DeviceType;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.RequiredArgsConstructor;

/**
 * 장비 API 고정 토큰 인증. {@link AuthConfig} 에서 /api/robot/*, /api/medication/* 에만 등록한다.
 * <ul>
 *   <li>Authorization 헤더 없음/형식 오류/모르는 토큰 → 401</li>
 *   <li>로봇 토큰으로 약품 API 호출 등 종류 불일치 → 403</li>
 * </ul>
 */
@RequiredArgsConstructor
public class DeviceTokenFilter extends OncePerRequestFilter {

    private static final String BEARER = "Bearer ";

    private final DeviceRepository deviceRepository;

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {

        String header = request.getHeader("Authorization");
        if (header == null || !header.startsWith(BEARER) || header.length() <= BEARER.length()) {
            writeError(response, HttpServletResponse.SC_UNAUTHORIZED, "UNAUTHORIZED", "Bearer 토큰이 필요합니다.");
            return;
        }

        String token = header.substring(BEARER.length()).trim();
        Optional<Device> device = deviceRepository.findByTokenHash(TokenHasher.sha256Hex(token))
                .filter(Device::isEnabled);
        if (device.isEmpty()) {
            writeError(response, HttpServletResponse.SC_UNAUTHORIZED, "UNAUTHORIZED", "유효하지 않은 토큰입니다.");
            return;
        }

        DeviceType required = requiredType(pathOf(request));
        if (required != null && device.get().getDeviceType() != required) {
            writeError(response, HttpServletResponse.SC_FORBIDDEN, "FORBIDDEN", "이 장비로는 호출할 수 없는 API 입니다.");
            return;
        }

        request.setAttribute(AuthenticatedDevice.ATTR,
                new AuthenticatedDevice(device.get().getDeviceId(), device.get().getDeviceType()));
        chain.doFilter(request, response);
    }

    private static String pathOf(HttpServletRequest request) {
        return request.getRequestURI().substring(request.getContextPath().length());
    }

    private static DeviceType requiredType(String path) {
        if (path.startsWith("/api/robot/")) {
            return DeviceType.ROBOT;
        }
        if (path.startsWith("/api/medication/")) {
            return DeviceType.MEDICATION;
        }
        return null;
    }

    private static void writeError(HttpServletResponse response, int status, String code, String message)
            throws IOException {
        response.setStatus(status);
        response.setContentType("application/json");
        response.setCharacterEncoding(StandardCharsets.UTF_8.name());
        // code/message 는 위의 고정 문자열뿐이라 따옴표 이스케이프가 필요 없다.
        response.getWriter().write("{\"code\":\"" + code + "\",\"message\":\"" + message + "\"}");
    }
}
