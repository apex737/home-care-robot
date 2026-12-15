package com.homecare.homecare.web;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

import org.springframework.core.io.FileSystemResource;
import org.springframework.core.io.Resource;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.homecare.homecare.capture.Capture;
import com.homecare.homecare.capture.CaptureRepository;
import com.homecare.homecare.capture.CaptureStorage;
import com.homecare.homecare.capture.dto.CaptureView;
import com.homecare.homecare.common.error.ApiException;
import com.homecare.homecare.event.EventMessageRepository;
import com.homecare.homecare.event.Incident;
import com.homecare.homecare.event.IncidentRepository;
import com.homecare.homecare.event.dto.EventMessageView;
import com.homecare.homecare.event.dto.IncidentView;

import lombok.RequiredArgsConstructor;

/** 관제 화면 조회 API (같은 LAN 전제, 인증 없음) */
@RestController
@RequestMapping("/api/web")
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class IncidentQueryController {

    private final IncidentRepository incidentRepository;
    private final EventMessageRepository messageRepository;
    private final CaptureRepository captureRepository;
    private final CaptureStorage storage;

    public record IncidentDetailView(IncidentView incident, List<EventMessageView> timeline,
                                     List<CaptureView> captures) {
    }

    /** 최근 사고 50건, 최신순 */
    @GetMapping("/incidents")
    public List<IncidentView> incidents() {
        return incidentRepository.findTop50ByOrderByIdDesc().stream().map(IncidentView::from).toList();
    }

    /** 사고 상세: 타임라인(message_seq 순) + 사진 */
    @GetMapping("/incidents/{id}")
    public IncidentDetailView incident(@PathVariable Long id) {
        Incident incident = incidentRepository.findById(id)
                .orElseThrow(() -> ApiException.notFound("INCIDENT_NOT_FOUND", "사고가 없습니다: " + id));
        return new IncidentDetailView(
                IncidentView.from(incident),
                messageRepository.findByIncidentIdOrderByMessageSeqAscIdAsc(id).stream()
                        .map(EventMessageView::from).toList(),
                captureRepository.findByIncidentIdOrderByCaptureSeqAscIdAsc(id).stream()
                        .map(CaptureView::from).toList());
    }

    /** 사진 파일 */
    @GetMapping("/captures/{id}/image")
    public ResponseEntity<Resource> image(@PathVariable Long id) {
        Capture capture = captureRepository.findById(id)
                .orElseThrow(() -> ApiException.notFound("CAPTURE_NOT_FOUND", "사진이 없습니다: " + id));
        Path path = storage.resolve(capture.getStorageKey());
        if (!Files.isReadable(path)) {
            throw ApiException.notFound("CAPTURE_FILE_MISSING", "사진 파일이 없습니다: " + id);
        }
        return ResponseEntity.ok().contentType(MediaType.IMAGE_JPEG).body(new FileSystemResource(path));
    }
}
