package com.farmland.intel.service;

import jakarta.annotation.PostConstruct;
import jakarta.annotation.Resource;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import java.sql.Timestamp;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 现场蓝牙设备与巡检打卡的存储层。
 *
 * 为什么不用 MyBatis-Plus 实体/Mapper：
 * 这三张表是「随 App 一起上线」的新表，用 JdbcTemplate 建表 + 原生 SQL
 * 可以做到首次启动自动建表（CREATE TABLE IF NOT EXISTS），
 * 用户装完安装包就能用，不需要额外执行 SQL 脚本。
 */
@Service
public class BleFieldService {

    private static final Logger log = LoggerFactory.getLogger(BleFieldService.class);

    @Resource
    private JdbcTemplate jdbc;

    /** 应用启动时确保表存在。失败只告警，不影响其它功能启动。 */
    @PostConstruct
    public void ensureSchema() {
        try {
            jdbc.execute("CREATE TABLE IF NOT EXISTS ble_reading (" +
                    "id BIGINT AUTO_INCREMENT PRIMARY KEY," +
                    "device_id VARCHAR(128) NOT NULL," +
                    "device_name VARCHAR(128) NULL," +
                    "plot_code VARCHAR(64) NULL," +
                    "temperature DECIMAL(6,2) NULL," +
                    "humidity DECIMAL(6,2) NULL," +
                    "pressure DECIMAL(8,2) NULL," +
                    "battery INT NULL," +
                    "raw_hex VARCHAR(512) NULL," +
                    "source VARCHAR(32) NULL," +
                    "read_at DATETIME NULL," +
                    "create_time DATETIME DEFAULT CURRENT_TIMESTAMP," +
                    "KEY idx_ble_plot (plot_code)," +
                    "KEY idx_ble_read_at (read_at)" +
                    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4");

            jdbc.execute("CREATE TABLE IF NOT EXISTS inspection_beacon (" +
                    "id BIGINT AUTO_INCREMENT PRIMARY KEY," +
                    "plot_code VARCHAR(64) NOT NULL," +
                    "plot_name VARCHAR(128) NULL," +
                    "beacon_uuid VARCHAR(64) NOT NULL," +
                    "major INT DEFAULT 0," +
                    "minor INT DEFAULT 0," +
                    "enabled TINYINT DEFAULT 1," +
                    "create_time DATETIME DEFAULT CURRENT_TIMESTAMP," +
                    "UNIQUE KEY uk_beacon (beacon_uuid, major, minor)" +
                    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4");

            jdbc.execute("CREATE TABLE IF NOT EXISTS inspection_record (" +
                    "id BIGINT AUTO_INCREMENT PRIMARY KEY," +
                    "user_id INT NULL," +
                    "username VARCHAR(64) NULL," +
                    "plot_code VARCHAR(64) NULL," +
                    "plot_name VARCHAR(128) NULL," +
                    "beacon_uuid VARCHAR(64) NULL," +
                    "major INT NULL," +
                    "minor INT NULL," +
                    "rssi INT NULL," +
                    "distance DECIMAL(5,2) NULL," +
                    "temperature DECIMAL(6,2) NULL," +
                    "humidity DECIMAL(6,2) NULL," +
                    "remark VARCHAR(255) NULL," +
                    "check_time DATETIME DEFAULT CURRENT_TIMESTAMP," +
                    "KEY idx_insp_user (user_id)," +
                    "KEY idx_insp_time (check_time)" +
                    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4");

            seedBeacons();
            log.info("[现场巡检] 蓝牙读数 / 信标 / 打卡三张表已就绪");
        } catch (Exception e) {
            log.warn("[现场巡检] 建表失败，蓝牙与打卡功能可能不可用：{}", e.getMessage());
        }
    }

    /** 首次部署时塞几条示例信标，方便现场直接演示，不塞空表。 */
    private void seedBeacons() {
        Integer count = jdbc.queryForObject("SELECT COUNT(*) FROM inspection_beacon", Integer.class);
        if (count != null && count > 0) {
            return;
        }
        String uuid = "f7826da6-4fa2-4e98-8024-bc5b71e0893e";
        insertBeacon("A1", "1 号大棚 · 番茄区", uuid, 1, 1);
        insertBeacon("A2", "2 号大棚 · 草莓区", uuid, 1, 2);
        insertBeacon("B1", "3 号大棚 · 育苗区", uuid, 2, 1);
    }

    private void insertBeacon(String plotCode, String plotName, String uuid, int major, int minor) {
        try {
            jdbc.update("INSERT INTO inspection_beacon (plot_code, plot_name, beacon_uuid, major, minor, enabled) " +
                            "VALUES (?,?,?,?,?,1)",
                    plotCode, plotName, uuid, major, minor);
        } catch (Exception e) {
            log.debug("示例信标已存在，跳过：{}", plotCode);
        }
    }

    // ---------------- 蓝牙读数 ----------------

    public Long saveReading(Map<String, Object> body) {
        String deviceId = str(body.get("deviceId"));
        if (deviceId == null || deviceId.isEmpty()) {
            throw new IllegalArgumentException("缺少设备标识 deviceId");
        }
        jdbc.update("INSERT INTO ble_reading " +
                        "(device_id, device_name, plot_code, temperature, humidity, pressure, battery, raw_hex, source, read_at) " +
                        "VALUES (?,?,?,?,?,?,?,?,?,?)",
                deviceId,
                str(body.get("deviceName")),
                str(body.get("plotCode")),
                num(body.get("temperature")),
                num(body.get("humidity")),
                num(body.get("pressure")),
                intOrNull(body.get("battery")),
                str(body.get("raw")),
                str(body.getOrDefault("source", "app")),
                new Timestamp(System.currentTimeMillis()));
        Long id = jdbc.queryForObject("SELECT LAST_INSERT_ID()", Long.class);
        return id;
    }

    public Map<String, Object> latestReading(String plotCode) {
        String sql = "SELECT * FROM ble_reading" +
                (plotCode != null && !plotCode.isEmpty() ? " WHERE plot_code = ?" : "") +
                " ORDER BY id DESC LIMIT 1";
        List<Map<String, Object>> rows = plotCode != null && !plotCode.isEmpty()
                ? jdbc.query(sql, (rs, i) -> mapReading(rs), plotCode)
                : jdbc.query(sql, (rs, i) -> mapReading(rs));
        return rows.isEmpty() ? null : rows.get(0);
    }

    public List<Map<String, Object>> listReadings(int limit) {
        int n = Math.min(Math.max(limit, 1), 200);
        return jdbc.query("SELECT * FROM ble_reading ORDER BY id DESC LIMIT " + n,
                (rs, i) -> mapReading(rs));
    }

    private Map<String, Object> mapReading(java.sql.ResultSet rs) throws java.sql.SQLException {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", rs.getLong("id"));
        m.put("deviceId", rs.getString("device_id"));
        m.put("deviceName", rs.getString("device_name"));
        m.put("plotCode", rs.getString("plot_code"));
        m.put("temperature", rs.getObject("temperature"));
        m.put("humidity", rs.getObject("humidity"));
        m.put("pressure", rs.getObject("pressure"));
        m.put("battery", rs.getObject("battery"));
        m.put("raw", rs.getString("raw_hex"));
        m.put("source", rs.getString("source"));
        m.put("readAt", rs.getTimestamp("read_at") == null ? null : rs.getTimestamp("read_at").toString());
        return m;
    }

    // ---------------- 信标 ----------------

    public List<Map<String, Object>> listBeacons() {
        return jdbc.query("SELECT * FROM inspection_beacon WHERE enabled = 1 ORDER BY plot_code",
                (rs, i) -> {
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("id", rs.getLong("id"));
                    m.put("plotCode", rs.getString("plot_code"));
                    m.put("plotName", rs.getString("plot_name"));
                    m.put("beaconUuid", rs.getString("beacon_uuid"));
                    m.put("major", rs.getInt("major"));
                    m.put("minor", rs.getInt("minor"));
                    return m;
                });
    }

    /** 按扫描到的 iBeacon 帧反查是哪个棚 */
    public Map<String, Object> matchBeacon(String uuid, Integer major, Integer minor) {
        if (uuid == null) {
            return null;
        }
        List<Map<String, Object>> rows = jdbc.query(
                "SELECT * FROM inspection_beacon WHERE LOWER(beacon_uuid) = LOWER(?) AND major = ? AND minor = ? AND enabled = 1",
                (rs, i) -> {
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("plotCode", rs.getString("plot_code"));
                    m.put("plotName", rs.getString("plot_name"));
                    return m;
                },
                uuid, major == null ? 0 : major, minor == null ? 0 : minor);
        return rows.isEmpty() ? null : rows.get(0);
    }

    public void upsertBeacon(String plotCode, String plotName, String uuid, Integer major, Integer minor) {
        Integer exists = jdbc.queryForObject(
                "SELECT COUNT(*) FROM inspection_beacon WHERE LOWER(beacon_uuid)=LOWER(?) AND major=? AND minor=?",
                Integer.class, uuid, major == null ? 0 : major, minor == null ? 0 : minor);
        if (exists != null && exists > 0) {
            jdbc.update("UPDATE inspection_beacon SET plot_code=?, plot_name=?, enabled=1 " +
                            "WHERE LOWER(beacon_uuid)=LOWER(?) AND major=? AND minor=?",
                    plotCode, plotName, uuid, major == null ? 0 : major, minor == null ? 0 : minor);
        } else {
            jdbc.update("INSERT INTO inspection_beacon (plot_code, plot_name, beacon_uuid, major, minor, enabled) " +
                            "VALUES (?,?,?,?,?,1)",
                    plotCode, plotName, uuid, major == null ? 0 : major, minor == null ? 0 : minor);
        }
    }

    // ---------------- 巡检打卡 ----------------

    public Long saveCheckin(Map<String, Object> body, Integer userId, String username) {
        String plotCode = str(body.get("plotCode"));
        if (plotCode == null || plotCode.isEmpty()) {
            throw new IllegalArgumentException("未识别到棚号，请靠近信标后重试");
        }
        jdbc.update("INSERT INTO inspection_record " +
                        "(user_id, username, plot_code, plot_name, beacon_uuid, major, minor, rssi, distance, temperature, humidity, remark, check_time) " +
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                userId,
                username,
                plotCode,
                str(body.get("plotName")),
                str(body.get("beaconUuid")),
                intOrNull(body.get("major")),
                intOrNull(body.get("minor")),
                intOrNull(body.get("rssi")),
                num(body.get("distance")),
                num(body.get("temperature")),
                num(body.get("humidity")),
                str(body.get("remark")),
                new Timestamp(System.currentTimeMillis()));
        return jdbc.queryForObject("SELECT LAST_INSERT_ID()", Long.class);
    }

    public List<Map<String, Object>> listCheckins(int limit, Integer userId) {
        int n = Math.min(Math.max(limit, 1), 200);
        String sql = "SELECT * FROM inspection_record" +
                (userId != null ? " WHERE user_id = " + userId : "") +
                " ORDER BY id DESC LIMIT " + n;
        return jdbc.query(sql, (rs, i) -> {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("id", rs.getLong("id"));
            m.put("username", rs.getString("username"));
            m.put("plotCode", rs.getString("plot_code"));
            m.put("plotName", rs.getString("plot_name"));
            m.put("major", rs.getObject("major"));
            m.put("minor", rs.getObject("minor"));
            m.put("rssi", rs.getObject("rssi"));
            m.put("distance", rs.getObject("distance"));
            m.put("temperature", rs.getObject("temperature"));
            m.put("humidity", rs.getObject("humidity"));
            m.put("remark", rs.getString("remark"));
            Timestamp t = rs.getTimestamp("check_time");
            m.put("checkTime", t == null ? null : t.toString());
            return m;
        });
    }

    /** 今日概览：打卡次数、覆盖棚数、最近一次传感器读数 */
    public Map<String, Object> summary(String plotCode) {
        Map<String, Object> out = new LinkedHashMap<>();
        try {
            Integer today = jdbc.queryForObject(
                    "SELECT COUNT(*) FROM inspection_record WHERE DATE(check_time) = CURDATE()", Integer.class);
            Integer plots = jdbc.queryForObject(
                    "SELECT COUNT(DISTINCT plot_code) FROM inspection_record WHERE DATE(check_time) = CURDATE()",
                    Integer.class);
            out.put("todayCheckins", today == null ? 0 : today);
            out.put("todayPlots", plots == null ? 0 : plots);
        } catch (Exception e) {
            out.put("todayCheckins", 0);
            out.put("todayPlots", 0);
        }
        out.put("latestReading", latestReading(plotCode));
        out.put("beacons", listBeacons());
        return out;
    }

    // ---------------- 小工具 ----------------

    private String str(Object o) {
        return o == null ? null : String.valueOf(o).trim();
    }

    private Double num(Object o) {
        if (o == null) return null;
        if (o instanceof Number) return ((Number) o).doubleValue();
        try {
            String s = String.valueOf(o).trim();
            return s.isEmpty() ? null : Double.parseDouble(s);
        } catch (NumberFormatException e) {
            return null;
        }
    }

    private Integer intOrNull(Object o) {
        if (o == null) return null;
        if (o instanceof Number) return ((Number) o).intValue();
        try {
            String s = String.valueOf(o).trim();
            return s.isEmpty() ? null : (int) Double.parseDouble(s);
        } catch (NumberFormatException e) {
            return null;
        }
    }

    public List<String> tableNames() {
        List<String> names = new ArrayList<>();
        names.add("ble_reading");
        names.add("inspection_beacon");
        names.add("inspection_record");
        return names;
    }
}
