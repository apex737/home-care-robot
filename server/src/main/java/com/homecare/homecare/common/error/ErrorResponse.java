package com.homecare.homecare.common.error;

/** 모든 오류 응답의 공통 형식: {"code": "...", "message": "..."} */
public record ErrorResponse(String code, String message) {
}
