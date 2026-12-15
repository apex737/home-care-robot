package com.homecare.homecare.web;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

/** 관제 화면이 처음 열릴 때 읽는 설정값 */
@RestController
public class WebConfigController {

    private final String streamBaseUrl;

    public WebConfigController(@Value("${homecare.stream.base-url:}") String streamBaseUrl) {
        this.streamBaseUrl = streamBaseUrl == null ? "" : streamBaseUrl.replaceAll("/+$", "");
    }

    public record WebConfig(String streamBaseUrl) {
    }

    /** stream_base_url 이 비어 있으면 화면은 영상 대신 stream_id 만 보여 준다 */
    @GetMapping("/api/web/config")
    public WebConfig config() {
        return new WebConfig(streamBaseUrl);
    }
}
