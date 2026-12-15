package com.homecare.homecare.capture.dto;

import java.time.Instant;

import com.fasterxml.jackson.annotation.JsonRawValue;
import com.homecare.homecare.capture.Capture;
import com.homecare.homecare.common.time.Times;

/** 관제 화면용 사진 정보 (사고 상세, SSE capture_added). 이미지는 image_url 로 받는다. */
public record CaptureView(
        Long id,
        Long incidentId,
        String eventId,
        String captureId,
        Integer captureSeq,
        Integer width,
        Integer height,
        Instant robotTs,
        Instant receivedAt,
        String imageUrl,
        @JsonRawValue String meta) {

    public static CaptureView from(Capture c) {
        return new CaptureView(c.getId(), c.getIncidentId(), c.getEventId(), c.getCaptureId(), c.getCaptureSeq(),
                c.getWidth(), c.getHeight(), Times.toInstant(c.getRobotTs()), Times.toInstant(c.getReceivedAt()),
                "/api/web/captures/" + c.getId() + "/image", c.getMeta());
    }
}
