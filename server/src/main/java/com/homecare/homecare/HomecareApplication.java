package com.homecare.homecare;

import java.util.TimeZone;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication
public class HomecareApplication {

	public static void main(String[] args) {
		// 서버 내부 시각은 모두 UTC. PC 시간대(KST)가 끼면 Hibernate 가 LocalDateTime 을
		// KST 로 보고 한 번 더 변환해 DB 값이 9시간 어긋난다.
		TimeZone.setDefault(TimeZone.getTimeZone("UTC"));
		SpringApplication.run(HomecareApplication.class, args);
	}

}
