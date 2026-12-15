package com.homecare.homecare.command;

import java.time.Duration;
import java.time.LocalDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

@Entity
@Table(name = "robot_commands")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class RobotCommand {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "robot_id", nullable = false, length = 50)
    private String robotId;

    @Enumerated(EnumType.STRING)
    @Column(name = "command_type", nullable = false, columnDefinition = "varchar(40)")
    private CommandType commandType;

    @Column(name = "event_id", length = 64)
    private String eventId;

    @Column(name = "incident_id")
    private Long incidentId;

    /** JSON 문자열 그대로 보관 */
    @Column(name = "parameters", columnDefinition = "json")
    private String parameters;

    @Enumerated(EnumType.STRING)
    @Column(name = "status", nullable = false, columnDefinition = "varchar(20)")
    private CommandStatus status;

    @Column(name = "error", length = 100)
    private String error;

    @Column(name = "created_at", nullable = false)
    private LocalDateTime createdAt;

    @Column(name = "first_sent_at")
    private LocalDateTime firstSentAt;

    @Column(name = "last_sent_at")
    private LocalDateTime lastSentAt;

    @Column(name = "send_count", nullable = false)
    private int sendCount;

    @Column(name = "finished_at")
    private LocalDateTime finishedAt;

    @Column(name = "acked_at")
    private LocalDateTime ackedAt;

    @Column(name = "expires_at", nullable = false)
    private LocalDateTime expiresAt;

    public static RobotCommand create(String robotId, CommandType type, String eventId, Long incidentId,
                                      String parametersJson, LocalDateTime now, Duration ttl) {
        RobotCommand c = new RobotCommand();
        c.robotId = robotId;
        c.commandType = type;
        c.eventId = eventId;
        c.incidentId = incidentId;
        c.parameters = parametersJson;
        c.status = CommandStatus.PENDING;
        c.createdAt = now;
        c.expiresAt = now.plus(ttl);
        return c;
    }

    /** heartbeat 응답에 실을 때마다 호출. 결과가 올 때까지 같은 명령을 계속 싣는다. */
    public void markSent(LocalDateTime now) {
        if (status == CommandStatus.PENDING) {
            status = CommandStatus.SENT;
            firstSentAt = now;
        }
        lastSentAt = now;
        sendCount++;
    }

    /**
     * command_result 반영. 이미 결과가 있으면(재보고) 바꾸지 않는다.
     * 만료된 뒤에 결과가 와도 로봇이 실제로 실행한 것이므로 결과로 덮는다.
     *
     * @return 처음 반영했으면 true
     */
    public boolean applyResult(boolean success, String error, LocalDateTime now) {
        if (CommandStatus.REPORTED.contains(status)) {
            return false;
        }
        this.status = success ? CommandStatus.COMPLETED : CommandStatus.FAILED;
        this.error = error;
        this.finishedAt = now;
        return true;
    }

    public void markAcked(LocalDateTime now) {
        ackedAt = now;
    }
}
