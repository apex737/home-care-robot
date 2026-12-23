package com.homecare.homecare.medication;

import java.time.Clock;
import java.time.Duration;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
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
    /** 전달은 했지만 시작 보고가 없는 작업을 중단할 때, 제어기가 idle 로 이만큼 있으면 시작 안 한 것으로 본다. */
    static final Duration ABORT_SETTLE = Duration.ofSeconds(10);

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

    /** 중단 요청 받은 작업 id → 요청 시각. 끝나면 지운다(서버 재시작 시 사라져도 되는 시연용 상태). */
    private final Map<Long, LocalDateTime> abortRequests = new ConcurrentHashMap<>();

    // ------------------------------------------------------------ 제어기 API

    /**
     * 상태를 기록하고 응답에 세 가지를 싣는다(12/22 명세).
     * - job: 제어기가 idle, 진행 중인 작업 없음, 터틀봇이 HOME 에 있을 때만 대기 작업 1개
     * - robot_dock_ready: 터틀봇이 HOME(Dobot 적재 위치)에 있고 연결됐고 응급이 아님
     * - abort_job_id: 담당자가 중단을 요청한 작업
     */
    @Transactional
    public MedicationHeartbeatResponse heartbeat(AuthenticatedDevice device, MedicationHeartbeatRequest req) {
        if (!device.deviceId().equals(req.controllerId())) {
            throw ApiException.forbidden("DEVICE_ID_MISMATCH", "토큰의 장비와 controller_id 가 다릅니다.");
        }
        LocalDateTime now = LocalDateTime.now(clock);
        String deviceId = req.controllerId();
        registry.update(req, now);
        settleAborts(deviceId, req, now);

        boolean dockReady = robotDockReady();
        String abortJobId = abortTarget(deviceId);
        Map<String, Object> job = null;
        // 약을 컨베이어 끝단에 두고 최대 120초만 기다리므로, 터틀봇이 HOME 에 있을 때만 새 작업을 준다.
        if ("idle".equals(req.state()) && dockReady
                && !jobRepository.existsByDeviceIdAndStatus(deviceId, MedicationJobStatus.PREPARING)) {
            job = jobRepository
                    .findFirstByDeviceIdAndStatusOrderByScheduledAtAscIdAsc(deviceId, MedicationJobStatus.SCHEDULED)
                    .filter(j -> !abortRequests.containsKey(j.getId()))
                    .map(j -> {
                        boolean first = j.getDispatchedAt() == null;
                        j.markDispatched(now);
                        if (first) {
                            log.info("약품 작업 전달 {} → {}", JobIds.format(j.getId()), deviceId);
                            publishJob(j);
                        }
                        return MedicationHeartbeatResponse.jobBody(j);
                    })
                    .orElse(null);
        }
        return new MedicationHeartbeatResponse(job, dockReady, abortJobId);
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
        job.applyEvent(req.step(), req.status(), req.errorCode(), now);
        eventRepository.save(MedicationJobEvent.builder()
                .jobId(id)
                .eventSeq(req.eventSeq())
                .step(req.step())
                .status(req.status())
                .error(errorText(req))
                .detail(storedDetail(req))
                .robotTs(Times.toUtc(req.ts()))
                .payloadHash(payloadHash)
                .receivedAt(now)
                .build());

        if (job.getStatus().isFinished()) {
            abortRequests.remove(id);
        }
        if (before != job.getStatus()) {
            if (job.getStatus() == MedicationJobStatus.PREPARED) {
                notifyRobot(job);
            }
            if (job.getStatus() == MedicationJobStatus.FAILED) {
                log.warn("약품 작업 {} {} step={} error={} — 자동 재실행하지 않음, 제어기 터미널에서 리셋 필요",
                        req.jobId(), req.status(), req.step(), job.getError());
            } else {
                log.info("약품 작업 {} {} → {}", req.jobId(), before, job.getStatus());
            }
        }
        publishJob(job);
        return ack;
    }

    /** 저장용 오류 문자열 "code: message" (255자) */
    private static String errorText(MedicationJobEventRequest req) {
        if (req.error() == null) {
            return null;
        }
        String code = req.error().code() == null ? "" : req.error().code();
        String msg = req.error().message();
        String text = msg == null || msg.isBlank() ? code : code + ": " + msg;
        return text.length() > 255 ? text.substring(0, 255) : text;
    }

    /** 화면에서 몇 번째 약·몇 번째 개수인지 보이도록 detail 에 순번과 장비를 함께 저장한다. */
    private String storedDetail(MedicationJobEventRequest req) {
        Map<String, Object> d = new LinkedHashMap<>();
        if (req.detail() != null) {
            d.putAll(req.detail());
        }
        if (req.itemIndex() != null) {
            d.put("item_index", req.itemIndex());
        }
        if (req.unitIndex() != null) {
            d.put("unit_index", req.unitIndex());
        }
        if (req.device() != null) {
            d.put("device", req.device());
        }
        return d.isEmpty() ? null : objectMapper.writeValueAsString(d);
    }

    // ------------------------------------------------------------ 중단

    /**
     * 담당자의 "중단". 제어기에 전달 전이면 바로 닫고, 전달했으면 heartbeat 의 abort_job_id 로 알린다.
     * 제어기는 지금 하는 물리 동작은 끝내고 aborted 이벤트를 보낸다.
     */
    @Transactional
    public MedicationJobView requestAbort(Long id) {
        MedicationJob job = jobRepository.findForUpdate(id)
                .orElseThrow(() -> ApiException.notFound("JOB_NOT_FOUND", "작업이 없습니다: " + id));
        if (job.getStatus().isFinished()) {
            throw ApiException.conflict("JOB_FINISHED", "이미 끝난 작업입니다: " + JobIds.format(id));
        }
        LocalDateTime now = LocalDateTime.now(clock);
        if (job.getStatus() == MedicationJobStatus.SCHEDULED && job.getDispatchedAt() == null) {
            job.abortBeforeStart(now);
            log.info("약품 작업 중단(전달 전) {}", JobIds.format(id));
        } else {
            abortRequests.putIfAbsent(id, now);
            log.info("약품 작업 중단 요청 {} → 다음 heartbeat 의 abort_job_id 로 전달", JobIds.format(id));
        }
        return publishJob(job);
    }

    /** 이 제어기의 중단 대상 작업 (가장 먼저 요청된 것) */
    private String abortTarget(String deviceId) {
        return abortRequests.entrySet().stream()
                .sorted(Map.Entry.comparingByValue())
                .map(Map.Entry::getKey)
                .filter(id -> jobRepository.findById(id).map(j -> j.getDeviceId().equals(deviceId)).orElse(false))
                .findFirst()
                .map(JobIds::format)
                .orElse(null);
    }

    /**
     * 전달은 했지만 시작 보고가 없는 작업을 중단한 경우: 제어기가 그 작업을 들고 있지 않은 채 idle 로
     * 10초 이상 지나면 시작하지 않은 것으로 보고 닫는다. 이미 끝난 작업은 목록에서 지운다.
     */
    private void settleAborts(String deviceId, MedicationHeartbeatRequest req, LocalDateTime now) {
        abortRequests.forEach((id, requestedAt) -> jobRepository.findById(id).ifPresentOrElse(job -> {
            if (job.getStatus().isFinished()) {
                abortRequests.remove(id);
                return;
            }
            boolean idleWithoutIt = "idle".equals(req.state()) && !JobIds.format(id).equals(req.currentJobId());
            if (job.getDeviceId().equals(deviceId) && job.getStatus() == MedicationJobStatus.SCHEDULED
                    && idleWithoutIt && Duration.between(requestedAt, now).compareTo(ABORT_SETTLE) >= 0) {
                job.abortBeforeStart(now);
                abortRequests.remove(id);
                log.info("약품 작업 중단 확정(제어기가 시작하지 않음) {}", JobIds.format(id));
                publishJob(job);
            }
        }, () -> abortRequests.remove(id)));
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
        return jobs.stream()
                .map(j -> MedicationJobView.from(j, events.getOrDefault(j.getId(), List.of()),
                        abortRequests.containsKey(j.getId())))
                .toList();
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

    /**
     * robot_dock_ready: 터틀봇이 연결돼 있고 HOME(Dobot 적재 위치)에 서 있고(docked=true) 응급이 아니고,
     * 복약 배달 중이 아님. 배달 명령(MEDICATION_REMINDER)이 나가 있거나 터틀봇이 delivering 이면 곧 HOME 을 떠나므로
     * false — 앞 작업 배달 직전에 다음 작업을 시작해 Dobot 이 약을 든 채 robot_not_ready 로 멈추는 것을 막는다.
     */
    public boolean robotDockReady() {
        return deviceRepository.findFirstByDeviceTypeAndEnabledTrueOrderByIdAsc(DeviceType.ROBOT)
                .flatMap(robot -> statusRepository.findById(robot.getDeviceId()))
                .map(s -> Boolean.TRUE.equals(s.getDocked())
                        && s.getConnectionState() == ConnectionState.ONLINE
                        && !"emergency".equals(s.getMode())
                        && !"delivering".equals(medicationState(s.getPayload()))
                        && !commandService.hasOpenCommand(s.getRobotId(), CommandType.MEDICATION_REMINDER))
                .orElse(false);
    }

    /** 마지막 heartbeat 의 medication.state (없으면 null) */
    @SuppressWarnings("unchecked")
    private String medicationState(String payload) {
        if (payload == null) {
            return null;
        }
        try {
            Object med = objectMapper.readValue(payload, Map.class).get("medication");
            return med instanceof Map<?, ?> m && m.get("state") != null ? m.get("state").toString() : null;
        } catch (RuntimeException e) {
            return null;
        }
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
        MedicationJobView view = MedicationJobView.from(job, eventRepository.findByJobIdOrderByEventSeqAsc(job.getId()),
                abortRequests.containsKey(job.getId()));
        publisher.publishEvent(new NotificationEvent("medication_job", view));
        return view;
    }
}
