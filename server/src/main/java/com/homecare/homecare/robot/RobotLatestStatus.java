package com.homecare.homecare.robot;

import java.time.LocalDateTime;
import java.time.ZoneOffset;

import com.homecare.homecare.robot.dto.HeartbeatRequest;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

@Entity
@Table(name = "robot_latest_status")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class RobotLatestStatus {

    @Id
    @Column(name = "robot_id", length = 50)
    private String robotId;

    @Column(name = "boot_id", nullable = false, length = 64)
    private String bootId;

    @Column(name = "seq", nullable = false)
    private long seq;

    @Column(name = "robot_ts")
    private LocalDateTime robotTs;

    @Column(name = "mode", nullable = false, length = 20)
    private String mode;

    @Column(name = "event_id", length = 64)
    private String eventId;

    @Column(name = "map_id", length = 50)
    private String mapId;

    @Column(name = "pose_x")
    private Double poseX;

    @Column(name = "pose_y")
    private Double poseY;

    @Column(name = "pose_yaw")
    private Double poseYaw;

    @Column(name = "room", length = 50)
    private String room;

    @Column(name = "nav_state", length = 20)
    private String navState;

    @Column(name = "battery")
    private Double battery;

    @Column(name = "docked")
    private Boolean docked;

    @Column(name = "payload", nullable = false, columnDefinition = "json")
    private String payload;

    @Column(name = "received_at", nullable = false)
    private LocalDateTime receivedAt;

    @Enumerated(EnumType.STRING)
    @Column(name = "connection_state", nullable = false, columnDefinition = "varchar(20)")
    private ConnectionState connectionState;

    @Column(name = "state_changed_at", nullable = false)
    private LocalDateTime stateChangedAt;

    public static RobotLatestStatus first(HeartbeatRequest req, String payload, LocalDateTime now) {
        RobotLatestStatus s = new RobotLatestStatus();
        s.robotId = req.robotId();
        s.connectionState = ConnectionState.ONLINE;
        s.stateChangedAt = now;
        s.copyFrom(req, payload, now);
        return s;
    }

    /**
     * heartbeat 반영. 같은 boot_id 에서 seq 가 저장값 이하이면 덮어쓰지 않고 false.
     * boot_id 가 바뀌면(재시작) seq 가 작아도 받아들인다.
     * DELAYED/OFFLINE 에서 돌아왔는지는 {@link #wasReconnected} 로 본다.
     */
    public boolean apply(HeartbeatRequest req, String payload, LocalDateTime now) {
        if (bootId.equals(req.bootId()) && req.seq() <= seq) {
            return false;
        }
        copyFrom(req, payload, now);
        if (connectionState != ConnectionState.ONLINE) {
            connectionState = ConnectionState.ONLINE;
            stateChangedAt = now;
        }
        return true;
    }

    public boolean wasReconnected(LocalDateTime now) {
        return connectionState == ConnectionState.ONLINE && now.equals(stateChangedAt);
    }

    private void copyFrom(HeartbeatRequest req, String payload, LocalDateTime now) {
        this.bootId = req.bootId();
        this.seq = req.seq();
        this.robotTs = req.ts() == null ? null : LocalDateTime.ofInstant(req.ts().toInstant(), ZoneOffset.UTC);
        this.mode = req.mode();
        this.eventId = req.eventId();
        this.mapId = req.mapId();
        this.poseX = req.pose() == null ? null : req.pose().x();
        this.poseY = req.pose() == null ? null : req.pose().y();
        this.poseYaw = req.pose() == null ? null : req.pose().yaw();
        this.room = req.room();
        this.navState = req.navState();
        this.battery = req.battery();
        this.docked = req.docked();
        this.payload = payload;
        this.receivedAt = now;
    }
}
