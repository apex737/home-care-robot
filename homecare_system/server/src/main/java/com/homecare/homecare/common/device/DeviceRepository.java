package com.homecare.homecare.common.device;

import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;

public interface DeviceRepository extends JpaRepository<Device, Long> {

    Optional<Device> findByTokenHash(String tokenHash);

    boolean existsByDeviceIdAndDeviceType(String deviceId, DeviceType deviceType);

    Optional<Device> findFirstByDeviceTypeAndEnabledTrueOrderByIdAsc(DeviceType deviceType);
}
