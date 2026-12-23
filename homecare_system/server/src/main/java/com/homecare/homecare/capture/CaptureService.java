package com.homecare.homecare.capture;

import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.time.Clock;
import java.time.LocalDateTime;
import java.util.Optional;
import java.util.Set;
import java.util.stream.Collectors;

import javax.imageio.ImageIO;

import org.springframework.context.ApplicationEventPublisher;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.multipart.MultipartFile;

import com.homecare.homecare.capture.dto.CaptureAck;
import com.homecare.homecare.capture.dto.CaptureMeta;
import com.homecare.homecare.capture.dto.CaptureView;
import com.homecare.homecare.common.auth.AuthenticatedDevice;
import com.homecare.homecare.common.auth.TokenHasher;
import com.homecare.homecare.common.error.ApiException;
import com.homecare.homecare.common.time.Times;
import com.homecare.homecare.event.Incident;
import com.homecare.homecare.event.IncidentRepository;
import com.homecare.homecare.notify.NotificationEvent;

import jakarta.validation.ConstraintViolation;
import jakarta.validation.Validator;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.ObjectMapper;

@Slf4j
@Service
@RequiredArgsConstructor
public class CaptureService {

    private final CaptureRepository captureRepository;
    private final IncidentRepository incidentRepository;
    private final CaptureStorage storage;
    private final ApplicationEventPublisher publisher;
    private final ObjectMapper objectMapper;
    private final Validator validator;
    private final Clock clock;

    /**
     * 1) meta 파싱·검증 (400), 토큰의 로봇과 일치 (403)
     * 2) 실제 JPEG 인지 확인 (400)
     * 3) 같은 capture_id 가 이미 있으면 이미지 해시 비교: 같으면 같은 200, 다르면 409
     * 4) 모르는 event_id 면 422 (로봇은 emergency_started ACK 뒤에만 올림, 약 30초 재시도)
     * 5) 파일 저장 → DB 저장 → 커밋 후 관제 알림
     */
    @Transactional
    public CaptureAck receive(AuthenticatedDevice device, String metaJson, MultipartFile image) {
        CaptureMeta meta = parseMeta(metaJson);
        if (!device.deviceId().equals(meta.robotId())) {
            throw ApiException.forbidden("ROBOT_ID_MISMATCH", "토큰의 로봇과 robot_id 가 다릅니다.");
        }

        byte[] bytes = readBytes(image);
        BufferedImage decoded = decodeJpeg(bytes);
        String sha256 = TokenHasher.sha256Hex(bytes);
        CaptureAck ack = new CaptureAck(meta.captureId(), meta.eventId());

        Optional<Capture> existing = captureRepository.findByRobotIdAndCaptureId(meta.robotId(), meta.captureId());
        if (existing.isPresent()) {
            if (existing.get().getSha256().equals(sha256)) {
                log.debug("중복 사진 {} — 같은 응답", meta.captureId());
                return ack;
            }
            throw ApiException.conflict("CAPTURE_CONFLICT", "같은 capture_id 에 다른 이미지입니다: " + meta.captureId());
        }

        Incident incident = incidentRepository.findByRobotIdAndEventId(meta.robotId(), meta.eventId())
                .orElseThrow(() -> ApiException.unprocessable("INCIDENT_NOT_FOUND",
                        "등록되지 않은 event_id 입니다: " + meta.eventId()));

        String key = storage.save(meta.robotId(), meta.eventId(), meta.captureId(), bytes);
        Capture capture = captureRepository.save(Capture.builder()
                .robotId(meta.robotId())
                .captureId(meta.captureId())
                .eventId(meta.eventId())
                .incidentId(incident.getId())
                .captureSeq(meta.seq())
                .storageKey(key)
                .contentType("image/jpeg")
                .sizeBytes(bytes.length)
                .width(decoded.getWidth())
                .height(decoded.getHeight())
                .sha256(sha256)
                .meta(objectMapper.writeValueAsString(meta))
                .robotTs(Times.toUtc(meta.ts()))
                .receivedAt(LocalDateTime.now(clock))
                .build());

        log.info("사진 저장 event={} capture={} seq={} {}x{}", meta.eventId(), meta.captureId(), meta.seq(),
                decoded.getWidth(), decoded.getHeight());
        publisher.publishEvent(new NotificationEvent("capture_added", CaptureView.from(capture)));
        return ack;
    }

    private CaptureMeta parseMeta(String metaJson) {
        CaptureMeta meta;
        try {
            meta = objectMapper.readValue(metaJson, CaptureMeta.class);
        } catch (JacksonException e) {
            throw badRequest("MALFORMED_META", "meta 를 읽을 수 없습니다.");
        }
        Set<ConstraintViolation<CaptureMeta>> violations = validator.validate(meta);
        if (!violations.isEmpty()) {
            String message = violations.stream()
                    .map(v -> v.getPropertyPath() + ": " + v.getMessage())
                    .collect(Collectors.joining(", "));
            throw badRequest("VALIDATION_FAILED", message);
        }
        return meta;
    }

    private static byte[] readBytes(MultipartFile image) {
        try {
            byte[] bytes = image.getBytes();
            if (bytes.length == 0) {
                throw badRequest("EMPTY_IMAGE", "image 가 비어 있습니다.");
            }
            return bytes;
        } catch (IOException e) {
            throw badRequest("UNREADABLE_IMAGE", "image 를 읽을 수 없습니다.");
        }
    }

    /** 확장자·Content-Type 은 믿지 않고 실제 바이트로 JPEG 여부와 크기를 확인 */
    private static BufferedImage decodeJpeg(byte[] bytes) {
        boolean jpegMagic = bytes.length > 3 && (bytes[0] & 0xFF) == 0xFF && (bytes[1] & 0xFF) == 0xD8;
        if (!jpegMagic) {
            throw badRequest("NOT_JPEG", "JPEG 이미지가 아닙니다.");
        }
        try {
            BufferedImage img = ImageIO.read(new ByteArrayInputStream(bytes));
            if (img == null) {
                throw badRequest("INVALID_IMAGE", "이미지를 해석할 수 없습니다.");
            }
            return img;
        } catch (IOException e) {
            throw badRequest("INVALID_IMAGE", "이미지를 해석할 수 없습니다.");
        }
    }

    private static ApiException badRequest(String code, String message) {
        return new ApiException(HttpStatus.BAD_REQUEST, code, message);
    }
}
