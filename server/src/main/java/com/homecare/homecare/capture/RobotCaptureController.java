package com.homecare.homecare.capture;

import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestAttribute;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

import com.homecare.homecare.capture.dto.CaptureAck;
import com.homecare.homecare.common.auth.AuthenticatedDevice;

import lombok.RequiredArgsConstructor;

@RestController
@RequestMapping("/api/robot")
@RequiredArgsConstructor
public class RobotCaptureController {

    private final CaptureService captureService;

    /** multipart/form-data: meta(JSON 문자열) + image(JPEG) */
    @PostMapping(path = "/captures", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public CaptureAck captures(@RequestAttribute(AuthenticatedDevice.ATTR) AuthenticatedDevice device,
                               @RequestPart("meta") String meta,
                               @RequestPart("image") MultipartFile image) {
        try {
            return captureService.receive(device, meta, image);
        } catch (DataIntegrityViolationException e) {
            // 같은 사진이 동시에 두 번 들어와 유일 제약에 걸린 경우: 이미 저장된 쪽과 비교해 200/409
            return captureService.receive(device, meta, image);
        }
    }
}
