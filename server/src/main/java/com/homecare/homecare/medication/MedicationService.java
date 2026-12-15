package com.homecare.homecare.medication;

import java.time.Clock;
import java.time.Duration;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.stream.Collectors;

import org.springframework.context.ApplicationEventPublisher;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.homecare.homecare.command.CommandType;
import com.homecare.homecare.command.RobotCommandService;
import com.homecare.homecare.common.auth.AuthenticatedDevice;
import com.homecare.homecare.common.auth.TokenHasher;
import com.homecare.homecare.common.device.DeviceRepository;
import com.homecare.homecare.common.device.DeviceType;
import com.homecare.homecare.common.error.ApiException;
import com.homecare.homecare.common.time.Times;
import com.homecare.homecare.medication.dto.MedicationHeartbeatRequest;
import com.homecare.homecare.medication.dto.MedicationHeartbeatResponse;
import com.homecare.homecare.medication.dto.MedicationJobEventRequest;
import com.homecare.homecare.medication.dto.MedicationJobView;
import com.homecare.homecare.notify.NotificationEvent;
import com.homecare.homecare.robot.ConnectionState;
import com.homecare.homecare.robot.RobotLatestStatusRepository;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import tools.jackson.databind.ObjectMapper;

@Slf4j
@Service
@RequiredArgsConstructor
public class MedicationService {

    public static final ZoneId KST = ZoneId.of("Asia/Seoul");
    /** 복약 시각 5분 전에 작업을 만든다(준비해 둘 시간). */
    static final Duration LEAD = Duration.ofMinutes(5);
    /** 서버를 늦게 켰을 때 복약 시각 10분 뒤까지는 만든다. 그보다 늦은 일정은 건너뛴다. */
    static final Duration GRACE = Duration.ofMinutes(10);
    /** 제어기가 시작하지 않은 작업은 예정 시각 15분 뒤 실패로 닫는다. */
    static final Duration START_TIMEOUT = Duration.ofMinutes(15);
    /** 복약 알림 명령 유효시간(로봇이 응급 중이면 그동안 결과가 failed 로 온다) */
    static final Duration REMINDER_TTL = Duration.ofMinutes(5);

    private static final DateTimeFormatter HHMM = DateTimeFormatter.ofPattern("HH:mm");

    public record JobEventAck(String jobId, int eventSeq) {
    }

    private final MedicationScheduleRepository scheduleRepository;
    private final MedicationJobRepository jobRepository;
    private final MedicationJobEventRepository eventRepository;
    private final MedicationDeviceRegistry registry;
    private final RobotCommandService commandService;
    private final DeviceRepository deviceRepository;
    private final RobotLatestStatusRepository statusRepository;
    private final ApplicationEventPublisher publisher;
    private final ObjectMapper objectMapper;
    private final Clock clock;

    // ------------------------------------------------------------ 제어기 API

    /**
     * 상태를 기록하고, 제어기가 idle 이고 진행 중인 작업이 없을 때만 대기 작업 1개를 싣는다.
     * error/estop 상태의 장비에는 작업을 주지 않는다.
     */
    @Transactional
    public MedicationHeartbeatResponse heartbeat(AuthenticatedDevice device, MedicationHeartbeatRequest req) {
        if (!device.deviceId().equals(req.deviceId())) {
            throw ApiException.forbidden("DEVICE_ID_MISMATCH", "토큰의 장비와 device_id 가 다릅니다.");
        }
        LocalDateTime now = LocalDateTime.now(clock);
        registry.update(req, now);

        if (!"idle".equals(req.state())
                || jobRepository.existsByDeviceIdAndStatus(req.deviceId(), MedicationJobStatus.PREPARING)) {
            return MedicationHeartbeatResponse.none();
        }
        // 마지막 팔이 HOME 에 선 로봇의 트레이에 약을 싣는다 → 로봇이 HOME 에 있어야 시작(12/15 인계 2-4).
        // 아니면 작업은 SCHEDULED 로 기다리고, 15분 지나면 not_started 로 닫힌다.
        if (!robotDocked()) {
            return MedicationHeartbeatResponse.none();
        }
        return jobRepository
                .findFirstByDeviceIdAndStatusOrderByScheduledAtAscIdAsc(req.deviceId(), MedicationJobStatus.SCHEDULED)
                .map(job -> {
                    boolean first = job.getDispatchedAt() == null;
                    job.markDispatched(now);
                    if (first) {
                        log.info("약품 작업 전달 {} → {}", JobIds.format(job.getId()), req.deviceId());
                        publishJob(job);
                    }
                    return MedicationHeartbeatResponse.job(job);
                })
                .orElseGet(MedicationHeartbeatResponse::none);
    }

    /** 진행 보고. 같은 (job_id, event_seq) 는 같은 내용이면 200, 다르면 409. */
    @Transactional
    public JobEventAck receiveEvent(AuthenticatedDevice device, MedicationJobEventRequest req) {
        Long id = JobIds.parse(req.jobId())
                .orElseThrow(() -> new ApiException(HttpStatus.BAD_REQUEST, "INVALID_JOB_ID", "job_id 형식 오류: " + req.jobId()));
        MedicationJob job = jobRepository.findForUpdate(id)
                .orElseThrow(() -> ApiException.notFound("JOB_NOT_FOUND", "작업이 없습니다: " + req.jobId()));
        if (!job.getDeviceId().equals(device.deviceId())) {
            throw ApiException.forbidden("DEVICE_ID_MISMATCH", "이 장비의 작업이 아닙니다: " + req.jobId());
        }

        String payloadHash = TokenHasher.sha256Hex(objectMapper.writeValueAsString(req));
        JobEventAck ack = new JobEventAck(req.jobId(), req.eventSeq());
        Optional<MedicationJobEvent> existing = eventRepository.findByJobIdAndEventSeq(id, req.eventSeq());
        if (existing.isPresent()) {
            if (existing.get().getPayloadHash().equals(payloadHash)) {
                return ack;
            }
            throw ApiException.conflict("EVENT_CONFLICT", "같은 event_seq 에 다른 내용입니다: " + req.jobId() + "#" + req.eventSeq());
        }

        LocalDateTime now = LocalDateTime.now(clock);
        MedicationJobStatus before = job.getStatus();
        job.applyEvent(req.step(), req.status(), req.error(), now);
        eventRepository.save(MedicationJobEvent.builder()
                .jobId(id)
                .eventSeq(req.eventSeq())
                .step(req.step())
                .status(req.status())
                .error(req.error())
                .detail(req.detail() == null ? null : objectMapper.writeValueAsString(req.detail()))
                .robotTs(Times.toUtc(req.ts()))
                .payloadHash(payloadHash)
                .receivedAt(now)
                .build());

        if (before != job.getStatus()) {
            if (job.getStatus() == MedicationJobStatus.PREPARED) {
                notifyRobot(job);
            }
            if (job.getStatus() == MedicationJobStatus.FAILED) {
                log.warn("약품 작업 실패 {} step={} error={} — 자동 재실행하지 않음", req.jobId(), req.step(), job.getError());
            } else {
                log.info("약품 작업 {} {} → {}", req.jobId(), before, job.getStatus());
            }
        }
        publishJob(job);
        return ack;
    }

    // ------------------------------------------------------------ 스케줄러

    /** 오늘(KST) 일정 중 [복약 5분 전, 복약 10분 뒤] 안에 있고 아직 안 만든 작업을 만든다. */
    @Transactional
    public void createDueJobs() {
        ZonedDateTime nowKst = ZonedDateTime.now(clock).withZoneSameInstant(KST);
        LocalDateTime nowUtc = LocalDateTime.now(clock);
        for (MedicationSchedule s : scheduleRepository.findByEnabledTrue()) {
            if (!s.runsOn(nowKst.getDayOfWeek())) {
                continue;
            }
            ZonedDateTime dose = nowKst.toLocalDate().atTime(s.getDoseTime()).atZone(KST);
            if (nowKst.isBefore(dose.minus(LEAD)) || nowKst.isAfter(dose.plus(GRACE))) {
                continue;
            }
            String runKey = s.getId() + ":" + dose.toLocalDate() + ":" + dose.format(HHMM);
            if (jobRepository.existsByRunKey(runKey)) {
                continue;
            }
            LocalDateTime scheduledAt = dose.withZoneSameInstant(ZoneOffset.UTC).toLocalDateTime();
            MedicationJob job = jobRepository.save(MedicationJob.fromSchedule(s, runKey, scheduledAt, nowUtc));
            log.info("약품 작업 생성 {} run_key={} {} → {}", JobIds.format(job.getId()), runKey, s.getMedicationId(),
                    s.getDestination());
            publishJob(job);
        }
    }

    /** 예정 시각 15분이 지나도 시작 안 된 작업은 실패(not_started)로 닫는다. */
    @Transactional
    public void expireStaleJobs() {
        LocalDateTime now = LocalDateTime.now(clock);
        for (MedicationJob job : jobRepository.findStaleForUpdate(MedicationJobStatus.SCHEDULED,
                now.minus(START_TIMEOUT))) {
            job.expire(now);
            log.warn("약품 작업 시작 안 됨 → 실패 {}", JobIds.format(job.getId()));
            publishJob(job);
        }
    }

    // ------------------------------------------------------------ 관제

    /** 담당자의 "지금 실행". 진행 중인 작업이 있으면 거절한다(한 번에 하나). */
    @Transactional
    public MedicationJobView createManualJob(Long scheduleId) {
        MedicationSchedule s = scheduleRepository.findById(scheduleId)
                .orElseThrow(() -> ApiException.notFound("SCHEDULE_NOT_FOUND", "일정이 없습니다: " + scheduleId));
        if (jobRepository.existsByDeviceIdAndStatus(s.getDeviceId(), MedicationJobStatus.PREPARING)) {
            throw ApiException.conflict("JOB_IN_PROGRESS", "진행 중인 약품 작업이 있습니다.");
        }
        LocalDateTime now = LocalDateTime.now(clock);
        MedicationJob job = jobRepository.save(
                MedicationJob.fromSchedule(s, "manual:" + UUID.randomUUID(), now, now));
        log.info("약품 작업 수동 생성 {} {}", JobIds.format(job.getId()), s.getMedicationId());
        return publishJob(job);
    }

    @Transactional(readOnly = true)
    public List<MedicationJobView> recentJobs() {
        List<MedicationJob> jobs = jobRepository.findTop20ByOrderByIdDesc();
        Map<Long, List<MedicationJobEvent>> events = eventRepository
                .findByJobIdInOrderByJobIdAscEventSeqAsc(jobs.stream().map(MedicationJob::getId).toList())
                .stream().collect(Collectors.groupingBy(MedicationJobEvent::getJobId));
        return jobs.stream().map(j -> MedicationJobView.from(j, events.getOrDefault(j.getId(), List.of()))).toList();
    }

    /**
     * 약이 준비되면 로봇에 medication_reminder 명령을 만든다(heartbeat 응답으로 전달).
     * 로봇이 응급 중이면 로봇이 failed(busy_emergency)로 거절한다.
     */
    private void notifyRobot(MedicationJob job) {
        deviceRepository.findFirstByDeviceTypeAndEnabledTrueOrderByIdAsc(DeviceType.ROBOT).ifPresentOrElse(robot -> {
            String name = job.getScheduleId() == null ? job.getMedicationId()
                    : scheduleRepository.findById(job.getScheduleId())
                            .map(MedicationSchedule::getMedicationName).orElse(job.getMedicationId());
            Map<String, Object> params = Map.of(
                    "job_id", JobIds.format(job.getId()),
                    "medication_id", job.getMedicationId(),
                    "medication_name", name,
                    "destination", job.getDestination());
            commandService.create(robot.getDeviceId(), CommandType.MEDICATION_REMINDER, null, null,
                    objectMapper.writeValueAsString(params), REMINDER_TTL);
        }, () -> log.warn("복약 알림을 보낼 로봇이 없습니다"));
    }

    /** 로봇이 연결돼 있고 HOME 에 있는가 (docked=true) */
    public boolean robotDocked() {
        return deviceRepository.findFirstByDeviceTypeAndEnabledTrueOrderByIdAsc(DeviceType.ROBOT)
                .flatMap(robot -> statusRepository.findById(robot.getDeviceId()))
                .map(s -> Boolean.TRUE.equals(s.getDocked()) && s.getConnectionState() == ConnectionState.ONLINE)
                .orElse(false);
    }

    // ------------------------------------------------------------ 일정 변경

    @Transactional
    public MedicationSchedule updateSchedule(Long id, java.time.LocalTime doseTime, Boolean enabled) {
        MedicationSchedule s = scheduleRepository.findById(id)
                .orElseThrow(() -> ApiException.notFound("SCHEDULE_NOT_FOUND", "일정이 없습니다: " + id));
        s.update(doseTime, enabled);
        log.info("복약 일정 변경 {} {} {}", id, s.getDoseTime(), s.isEnabled() ? "사용" : "중지");
        return s;
    }

    private MedicationJobView publishJob(MedicationJob job) {
        MedicationJobView view = MedicationJobView.from(job, eventRepository.findByJobIdOrderByEventSeqAsc(job.getId()));
        publisher.publishEvent(new NotificationEvent("medication_job", view));
        return view;
    }
}
