package com.homecare.homecare.capture;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardCopyOption;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import lombok.extern.slf4j.Slf4j;

/**
 * 사진 파일 저장소. homecare.storage.capture-dir 아래에 {robot_id}/{event_id}/{capture_id}.jpg 로 둔다.
 * 임시 파일에 쓴 뒤 옮겨서, 쓰다 만 파일이 보이지 않게 한다.
 */
@Slf4j
@Component
public class CaptureStorage {

    private final Path root;

    public CaptureStorage(@Value("${homecare.storage.capture-dir}") String dir) {
        this.root = Paths.get(dir).toAbsolutePath().normalize();
        log.info("사진 저장 위치: {}", root);
    }

    /** @return DB 에 저장할 상대 경로(storage_key) */
    public String save(String robotId, String eventId, String captureId, byte[] bytes) {
        String key = robotId + "/" + eventId + "/" + captureId + ".jpg";
        Path target = resolve(key);
        try {
            Files.createDirectories(target.getParent());
            Path tmp = Files.createTempFile(target.getParent(), captureId, ".tmp");
            Files.write(tmp, bytes);
            Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
            return key;
        } catch (IOException e) {
            throw new UncheckedIOException("사진 저장 실패: " + key, e);
        }
    }

    public Path resolve(String key) {
        Path path = root.resolve(key).normalize();
        if (!path.startsWith(root)) {
            throw new IllegalArgumentException("저장소 밖 경로: " + key);
        }
        return path;
    }
}
